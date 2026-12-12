"""Structural ABAP CDS DDL parser supporting multiline views, annotations, parameters, and associations."""

import re
from typing import Any, Optional

from app.models.cds import (
    CDSAnnotation,
    CDSAssociationMetadata,
    CDSFieldMetadata,
    CDSJoinMetadata,
    CDSParameterMetadata,
    CDSViewMetadata,
)
from app.models.common import (
    AggregationBehavior,
    CDSEntityType,
    FieldSemanticClass,
    TypeVerificationState,
)


class DDLParser:
    """Deterministic parser for ABAP CDS DDL source code (view entity and DDIC-based view)."""

    _DEFINE_RE = re.compile(
        r"(?is)\bdefine\s+(?:(root)\s+)?(view\s+entity|view)\s+([A-Za-z0-9_/]+)"
    )
    _SELECT_FROM_RE = re.compile(
        r"(?is)\bas\s+select\s+from\s+([A-Za-z0-9_/]+)(?:\s*\((.*?)\))?(?:\s+as\s+([A-Za-z0-9_]+))?"
    )
    _ASSOC_RE = re.compile(
        r"(?is)\bassociation\s*(?:\[\s*([^\]]*)\s*\]|\bof\s+(?:exact\s+one|zero\s+to\s+one|one|many)\b)?\s*to\s+([A-Za-z0-9_/]+)(?:\s+as\s+([A-Za-z0-9_]+))?(?:\s+with\s+default\s+filter\b.*?)?\s+on\s+(.*?)(?=\bassociation\b|\binner\b|\bleft\b|\bright\b|\bcross\b|\{|$)"
    )
    _JOIN_RE = re.compile(
        r"(?is)\b((?:left\s+outer(?:\s+to\s+(?:one|many))?|right\s+outer|inner|cross)\s+join)\s+([A-Za-z0-9_/]+)(?:\s+as\s+([A-Za-z0-9_]+))?\s+on\s+(.*?)(?=\bassociation\b|\binner\b|\bleft\b|\bright\b|\bcross\b|\{|$)"
    )

    @staticmethod
    def strip_comments(ddl: str) -> str:
        """Remove // line comments and /* ... */ block comments while preserving string literals."""
        out: list[str] = []
        i = 0
        n = len(ddl)
        in_str = False
        while i < n:
            ch = ddl[i]
            if ch == "'":
                in_str = not in_str
                out.append(ch)
                i += 1
            elif not in_str and ddl[i : i + 2] == "//":
                while i < n and ddl[i] != "\n":
                    i += 1
            elif not in_str and ddl[i : i + 2] == "/*":
                end = ddl.find("*/", i + 2)
                i = n if end == -1 else end + 2
            else:
                out.append(ch)
                i += 1
        return "".join(out)

    @staticmethod
    def _find_matching_brace(text: str, open_idx: int, open_ch: str = "{", close_ch: str = "}") -> int:
        depth = 0
        in_str = False
        for idx in range(open_idx, len(text)):
            ch = text[idx]
            if ch == "'":
                in_str = not in_str
            elif not in_str:
                if ch == open_ch:
                    depth += 1
                elif ch == close_ch:
                    depth -= 1
                    if depth == 0:
                        return idx
        return -1

    @classmethod
    def _parse_annotations_block(cls, text: str, scope: str) -> tuple[list[CDSAnnotation], str]:
        """Extract leading @Annotations from a header or field snippet and return (annotations, remainder)."""
        annotations: list[CDSAnnotation] = []
        pos = 0
        n = len(text)
        while pos < n:
            while pos < n and text[pos].isspace():
                pos += 1
            if pos >= n or text[pos] != "@":
                break
            pos += 1
            name_start = pos
            while pos < n and (text[pos].isalnum() or text[pos] in "._"):
                pos += 1
            name = text[name_start:pos].strip()
            while pos < n and text[pos].isspace():
                pos += 1
            value: Any = True
            raw_val = ""
            if pos < n and text[pos] == ":":
                pos += 1
                while pos < n and text[pos].isspace():
                    pos += 1
                val_start = pos
                if pos < n and text[pos] == "{":
                    end = cls._find_matching_brace(text, pos, "{", "}")
                    pos = n if end == -1 else end + 1
                elif pos < n and text[pos] == "[":
                    end = cls._find_matching_brace(text, pos, "[", "]")
                    pos = n if end == -1 else end + 1
                elif pos < n and text[pos] == "'":
                    pos += 1
                    while pos < n:
                        if text[pos] == "'":
                            if pos + 1 < n and text[pos + 1] == "'":
                                pos += 2
                                continue
                            pos += 1
                            break
                        pos += 1
                else:
                    while pos < n and not text[pos].isspace() and text[pos] not in ",}":
                        pos += 1
                raw_val = text[val_start:pos].strip()
                value = cls._normalize_annotation_value(raw_val)
            annotations.append(
                CDSAnnotation(name=name, value=value, raw=f"@{name}: {raw_val}" if raw_val else f"@{name}", scope=scope)
            )
            # Flatten structured group annotations such as @VDM: { viewType: #BASIC }
            if isinstance(raw_val, str) and raw_val.startswith("{") and raw_val.endswith("}"):
                cls._flatten_group_annotation(name, raw_val[1:-1], scope, annotations)
        return annotations, text[pos:].strip()

    @classmethod
    def _flatten_group_annotation(
        cls, prefix: str, body: str, scope: str, out: list[CDSAnnotation]
    ) -> None:
        """Flatten nested { key: value } annotation objects into dotted CDSAnnotation entries."""
        for item in cls._split_top_level_commas(body):
            if ":" not in item:
                continue
            k, v = item.split(":", 1)
            sub_name = f"{prefix}.{k.strip()}"
            raw_v = v.strip()
            out.append(
                CDSAnnotation(
                    name=sub_name,
                    value=cls._normalize_annotation_value(raw_v),
                    raw=f"@{sub_name}: {raw_v}",
                    scope=scope,
                )
            )
            if raw_v.startswith("{") and raw_v.endswith("}"):
                cls._flatten_group_annotation(sub_name, raw_v[1:-1], scope, out)

    @staticmethod
    def _normalize_annotation_value(raw: str) -> Any:
        if not raw:
            return True
        if raw.lower() == "true":
            return True
        if raw.lower() == "false":
            return False
        if raw.startswith("'") and raw.endswith("'") and len(raw) >= 2:
            return raw[1:-1]
        if raw.startswith("[") and raw.endswith("]"):
            inner = raw[1:-1].strip()
            if not inner:
                return []
            return [item.strip().strip("'") for item in inner.split(",")]
        return raw

    @classmethod
    def _split_top_level_commas(cls, text: str) -> list[str]:
        """Split a projection or parameter list on commas outside quotes, parentheses, braces, and brackets."""
        items: list[str] = []
        buf: list[str] = []
        paren = 0
        brace = 0
        bracket = 0
        in_str = False
        for ch in text:
            if ch == "'":
                in_str = not in_str
                buf.append(ch)
            elif not in_str:
                if ch == "(":
                    paren += 1
                elif ch == ")":
                    paren = max(0, paren - 1)
                elif ch == "{":
                    brace += 1
                elif ch == "}":
                    brace = max(0, brace - 1)
                elif ch == "[":
                    bracket += 1
                elif ch == "]":
                    bracket = max(0, bracket - 1)
                elif ch == "," and paren == 0 and brace == 0 and bracket == 0:
                    item = "".join(buf).strip()
                    if item:
                        items.append(item)
                    buf = []
                    continue
                buf.append(ch)
            else:
                buf.append(ch)
        last = "".join(buf).strip()
        if last:
            items.append(last)
        return items

    @classmethod
    def parse(
        cls,
        ddl_source: str,
        cds_name_hint: str = "",
        sap_system_id: str = "S3D",
        sap_client: str = "",
    ) -> CDSViewMetadata:
        """Parse complete ABAP CDS DDL source into structured CDSViewMetadata."""
        cleaned = cls.strip_comments(ddl_source)
        def_match = cls._DEFINE_RE.search(cleaned)
        if not def_match:
            return CDSViewMetadata(
                sap_system_id=sap_system_id,
                sap_client=sap_client,
                cds_name=cds_name_hint.upper() or "UNKNOWN",
                ddls_name=cds_name_hint.upper() or "UNKNOWN",
                ddl_source=ddl_source,
                metadata_warnings=["Could not locate 'define view [entity]' statement in DDL source."],
            )

        header_text = cleaned[: def_match.start()]
        header_annotations, _ = cls._parse_annotations_block(header_text, scope="HEADER")

        kind_kw = " ".join(def_match.group(2).lower().split())
        entity_type = (
            CDSEntityType.VIEW_ENTITY
            if kind_kw == "view entity"
            else CDSEntityType.DDIC_BASED_VIEW
        )
        entity_name = def_match.group(3).strip()

        # Locate body { ... }
        # First locate 'as select from' to isolate parameters cleanly
        after_define = cleaned[def_match.end() :]
        select_match = cls._SELECT_FROM_RE.search(after_define)

        parameters: list[CDSParameterMetadata] = []
        primary_source = "UNKNOWN"
        primary_alias = ""
        from_clause_tail = ""
        projection_body = ""
        trailing_clause = ""

        if select_match:
            param_section = after_define[: select_match.start()].strip()
            if param_section.lower().startswith("with parameters"):
                raw_params = param_section[len("with parameters") :].strip()
                parameters = cls._parse_parameters(raw_params)

            primary_source = select_match.group(1).strip()
            primary_alias = (select_match.group(3) or "").strip()
            rest_after_from = after_define[select_match.end() :]

            # Find projection '{' carefully (skip '{' only if inside header; after select from, first '{' starts projection)
            brace_open = rest_after_from.find("{")
            if brace_open != -1:
                from_clause_tail = rest_after_from[:brace_open].strip()
                brace_close = cls._find_matching_brace(rest_after_from, brace_open, "{", "}")
                if brace_close != -1:
                    projection_body = rest_after_from[brace_open + 1 : brace_close].strip()
                    trailing_clause = rest_after_from[brace_close + 1 :].strip()

        joins = cls._parse_joins(from_clause_tail)
        associations = cls._parse_associations(from_clause_tail, source_entity=entity_name)
        fields, exposed_assocs = cls._parse_projection_fields(
            projection_body, default_source=primary_alias or primary_source
        )

        # Mark exposed associations
        assoc_map = {a.name.lower(): a for a in associations}
        for exp in exposed_assocs:
            if exp.lower() in assoc_map:
                assoc_map[exp.lower()].is_exposed = True

        # Extract parameter dependencies from source(...) call if present
        if select_match and select_match.group(2):
            source_param_text = select_match.group(2)
            for p in parameters:
                if f"$parameters.{p.name}" in source_param_text or f":{p.name}" in source_param_text:
                    p.used_in_expressions.append(f"source_param({primary_source})")

        # Header classification helpers
        vdm_type = "UNKNOWN"
        is_private_vdm = False
        api_release_state = "UNKNOWN"
        supported_capabilities: list[str] = []
        modeling_pattern = "UNKNOWN"
        analytical_cat = "UNKNOWN"
        auth_behavior = "UNKNOWN"
        for ann in header_annotations:
            low = ann.name.lower()
            if low == "vdm.viewtype":
                vdm_type = str(ann.value)
            elif low == "vdm.private":
                is_private_vdm = bool(ann.value is True or str(ann.value).lower() == "true")
            elif low in ("api.releasestate", "objectmodel.lifecycle.contract"):
                api_release_state = str(ann.value)
            elif low == "objectmodel.supportedcapabilities":
                if isinstance(ann.value, list):
                    supported_capabilities = [str(x) for x in ann.value]
                else:
                    supported_capabilities = [str(ann.value)]
            elif low == "objectmodel.modelingpattern":
                modeling_pattern = str(ann.value)
            elif low == "analytics.datacategory":
                analytical_cat = str(ann.value)
            elif low == "accesscontrol.authorizationcheck":
                auth_behavior = str(ann.value)

        source_deps = [primary_source] if primary_source != "UNKNOWN" else []
        for j in joins:
            if j.target_entity not in source_deps:
                source_deps.append(j.target_entity)

        where_clause = None
        group_by_fields: list[str] = []
        if trailing_clause:
            where_m = re.search(r"(?is)\bwhere\b\s+(.*?)(?=\bgroup\s+by\b|\bhaving\b|\bunion\b|;|$)", trailing_clause)
            if where_m:
                where_clause = where_m.group(1).strip()
            gb_m = re.search(r"(?is)\bgroup\s+by\b\s+(.*?)(?=\bhaving\b|\bunion\b|;|$)", trailing_clause)
            if gb_m:
                group_by_fields = [x.strip() for x in gb_m.group(1).split(",") if x.strip()]

        return CDSViewMetadata(
            sap_system_id=sap_system_id,
            sap_client=sap_client,
            cds_name=entity_name,
            ddls_name=(cds_name_hint or entity_name).upper(),
            entity_type=entity_type,
            ddl_source=ddl_source,
            header_annotations=header_annotations,
            vdm_type=vdm_type,
            is_private_vdm=is_private_vdm,
            api_release_state=api_release_state,
            supported_capabilities=supported_capabilities,
            modeling_pattern=modeling_pattern,
            analytical_category=analytical_cat,
            authorization_behavior=auth_behavior,
            primary_source=primary_source,
            source_dependencies=source_deps,
            parameters=parameters,
            fields=fields,
            associations=associations,
            joins=joins,
            where_clause=where_clause,
            group_by_fields=group_by_fields,
        )

    @classmethod
    def _parse_parameters(cls, raw_params: str) -> list[CDSParameterMetadata]:
        params: list[CDSParameterMetadata] = []
        for item in cls._split_top_level_commas(raw_params):
            anns, rest = cls._parse_annotations_block(item, scope="PARAMETER")
            if ":" not in rest:
                continue
            name_part, type_part = rest.split(":", 1)
            param_name = name_part.strip()
            data_type = type_part.strip()
            default_val = None
            hidden = any(a.name.lower() == "consumption.hidden" and a.value is True for a in anns)
            derivation = next(
                (str(a.value) for a in anns if a.name.lower().startswith("consumption.derivation")),
                None,
            )
            def_ann = next(
                (str(a.value) for a in anns if a.name.lower() == "consumption.defaultvalue"),
                None,
            )
            if def_ann:
                default_val = def_ann
            params.append(
                CDSParameterMetadata(
                    name=param_name,
                    data_type=data_type,
                    default_value=default_val,
                    derivation=derivation,
                    hidden=hidden,
                    annotations=anns,
                )
            )
        return params

    @classmethod
    def _parse_joins(cls, clause: str) -> list[CDSJoinMetadata]:
        joins: list[CDSJoinMetadata] = []
        for m in cls._JOIN_RE.finditer(clause):
            joins.append(
                CDSJoinMetadata(
                    join_type=" ".join(m.group(1).upper().split()),
                    target_entity=m.group(2).strip(),
                    alias=(m.group(3) or "").strip() or None,
                    on_condition=m.group(4).strip(),
                )
            )
        return joins

    @classmethod
    def _parse_associations(cls, clause: str, source_entity: str) -> list[CDSAssociationMetadata]:
        assocs: list[CDSAssociationMetadata] = []
        for m in cls._ASSOC_RE.finditer(clause):
            card = (m.group(1) or "").strip()
            target = m.group(2).strip()
            alias = (m.group(3) or target).strip()
            on_cond = m.group(4).strip()
            src_fields = re.findall(r"\$projection\.([A-Za-z0-9_]+)", on_cond)
            tgt_fields = re.findall(rf"\b{re.escape(alias)}\.([A-Za-z0-9_]+)", on_cond)
            assocs.append(
                CDSAssociationMetadata(
                    name=alias,
                    source_entity=source_entity,
                    target_entity=target,
                    cardinality=card or "UNKNOWN",
                    on_condition=on_cond,
                    source_fields=src_fields,
                    target_fields=tgt_fields,
                )
            )
        return assocs

    @classmethod
    def _parse_projection_fields(
        cls, body: str, default_source: str
    ) -> tuple[list[CDSFieldMetadata], list[str]]:
        fields: list[CDSFieldMetadata] = []
        exposed_assocs: list[str] = []

        for raw_item in cls._split_top_level_commas(body):
            anns, expr = cls._parse_annotations_block(raw_item, scope="FIELD")
            if not expr:
                continue

            is_key = False
            if re.match(r"(?is)^key\s+", expr):
                is_key = True
                expr = re.sub(r"(?is)^key\s+", "", expr, count=1).strip()

            # Exposed association check (starts with _ and has no parentheses/operators, optionally 'as Alias')
            if expr.startswith("_") and not re.search(r"[()+\-*/]", expr):
                assoc_name = expr.split()[0].strip()
                exposed_assocs.append(assoc_name)
                continue

            # Split final 'as <Alias>' outside parentheses
            alias, source_expr = cls._split_alias(expr)
            src_entity = default_source
            src_field = source_expr
            existing_calc: Optional[str] = None
            expr_category = "DIRECT"
            parsed_abap_type = "UNKNOWN"
            parsed_len: Optional[int] = None
            parsed_dec: Optional[int] = None
            type_verif = TypeVerificationState.UNKNOWN

            if re.fullmatch(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+", source_expr):
                src_entity, src_field = source_expr.split(".", 1)
                expr_category = "RENAMED" if (alias and alias.lower() != src_field.lower()) else "DIRECT"
            elif re.fullmatch(r"[A-Za-z0-9_]+", source_expr):
                src_field = source_expr
                expr_category = "RENAMED" if (alias and alias.lower() != src_field.lower()) else "DIRECT"
            elif source_expr.startswith("_") and "." in source_expr and not re.search(r"[()+\-*/]", source_expr):
                # Association path expression e.g. _Customer.CustomerName
                src_entity, src_field = source_expr.split(".", 1)
                expr_category = "ASSOCIATION_PATH"
            else:
                existing_calc = source_expr
                src_field = alias or source_expr
                low_e = source_expr.lower()
                if "$parameters." in low_e:
                    expr_category = "PARAMETER_DEPENDENT"
                elif re.search(r"(?is)\bcase\b", source_expr):
                    expr_category = "CASE_EXPRESSION"
                elif re.search(r"(?is)\bcast\s*\(", source_expr):
                    expr_category = "CAST_EXPRESSION"
                    cm = re.search(
                        r"(?is)\bcast\s*\(.*?\bas\s+abap\.([a-z0-9_]+)(?:\s*\(\s*(\d+)(?:\s*,\s*(\d+))?\s*\))?",
                        source_expr,
                    )
                    if cm:
                        parsed_abap_type = cm.group(1).upper()
                        parsed_len = int(cm.group(2)) if cm.group(2) else None
                        parsed_dec = int(cm.group(3)) if cm.group(3) else None
                        type_verif = TypeVerificationState.SOURCE_PARSED
                elif re.search(r"[A-Za-z_][A-Za-z0-9_]*\s*\(", source_expr):
                    expr_category = "FUNCTION_RESULT"
                else:
                    expr_category = "CALCULATED"

            technical_name = alias or src_field
            projected_alias = alias or src_field

            curr_ref = None
            qty_ref = None
            text_ref = None
            fk_assoc = None
            agg_behavior = AggregationBehavior.NONE
            sem_classes: list[FieldSemanticClass] = []
            if is_key:
                sem_classes.append(FieldSemanticClass.KEY)

            curr_sem_verif = TypeVerificationState.UNKNOWN
            qty_sem_verif = TypeVerificationState.UNKNOWN

            for ann in anns:
                low = ann.name.lower()
                if low == "semantics.amount.currencycode":
                    curr_ref = str(ann.value)
                    sem_classes.append(FieldSemanticClass.MONETARY_AMOUNT)
                    curr_sem_verif = TypeVerificationState.SOURCE_PARSED
                elif low == "semantics.quantity.unitofmeasure":
                    qty_ref = str(ann.value)
                    sem_classes.append(FieldSemanticClass.QUANTITY)
                    qty_sem_verif = TypeVerificationState.SOURCE_PARSED
                elif low == "semantics.currencycode" and ann.value is True:
                    sem_classes.append(FieldSemanticClass.CURRENCY_CODE)
                    curr_sem_verif = TypeVerificationState.SOURCE_PARSED
                elif low == "semantics.unitofmeasure" and ann.value is True:
                    sem_classes.append(FieldSemanticClass.UNIT_OF_MEASURE)
                    qty_sem_verif = TypeVerificationState.SOURCE_PARSED
                elif low == "semantics.text" and ann.value is True:
                    sem_classes.append(FieldSemanticClass.TEXT)
                elif low == "objectmodel.text.association":
                    text_ref = str(ann.value)
                elif low == "objectmodel.foreignkey.association":
                    fk_assoc = str(ann.value)
                elif low == "aggregation.default":
                    val = str(ann.value).upper()
                    if val == "#SUM":
                        agg_behavior = AggregationBehavior.ADDITIVE
                        sem_classes.append(FieldSemanticClass.ADDITIVE_MEASURE)
                    elif val in ("#MIN", "#MAX", "#NONE", "#AVG"):
                        agg_behavior = AggregationBehavior.NON_ADDITIVE

            fields.append(
                CDSFieldMetadata(
                    technical_name=technical_name,
                    projected_alias=projected_alias,
                    source_entity=src_entity,
                    source_field=src_field,
                    source_expression=source_expr,
                    expression_category=expr_category,
                    abap_data_type=parsed_abap_type,
                    type_verification=type_verif,
                    length=parsed_len,
                    decimal_places=parsed_dec,
                    currency_semantics_verification=curr_sem_verif,
                    quantity_semantics_verification=qty_sem_verif,
                    is_key=is_key,
                    annotations=anns,
                    currency_reference=curr_ref,
                    quantity_unit_reference=qty_ref,
                    text_reference=text_ref,
                    foreign_key_association=fk_assoc,
                    existing_calculation=existing_calc,
                    aggregation_behavior=agg_behavior,
                    semantic_classes=list(dict.fromkeys(sem_classes)),
                )
            )
        return fields, exposed_assocs

    @staticmethod
    def _split_alias(expr: str) -> tuple[Optional[str], str]:
        """Extract trailing 'as Alias' outside parentheses/quotes."""
        m = re.search(r"(?is)\s+as\s+([A-Za-z0-9_]+)\s*$", expr)
        if not m:
            return None, expr.strip()
        prefix = expr[: m.start()].strip()
        # Ensure balanced parentheses in prefix
        if prefix.count("(") == prefix.count(")"):
            return m.group(1).strip(), prefix
        return None, expr.strip()
