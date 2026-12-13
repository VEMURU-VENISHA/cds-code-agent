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
        r"(?is)\bdefine\s+(?:(root|transient)\s+)?(view\s+entity|projection\s+view|view)\s+([A-Za-z0-9_/]+)"
    )
    _DEFINE_ROLE_RE = re.compile(
        r"(?is)\bdefine\s+role\s+([A-Za-z0-9_/]+)\s*\{\s*grant\s+select\s+on\s+([A-Za-z0-9_/]+)"
    )
    _SELECT_FROM_RE = re.compile(
        r"(?is)\bas\s+(?:select\s+from|projection\s+on)\s+([A-Za-z0-9_/]+)(?:\s*\((.*?)\))?(?:\s+(?:redirected\s+to\s+[A-Za-z0-9_/]+|as\s+([A-Za-z0-9_]+)))?"
    )
    _ASSOC_RE = re.compile(
        r"(?is)\bassociation\s*(?:\[\s*([^\]]*)\s*\]|\bof\s+(?:exact\s+one|zero\s+to\s+one|one|many)\b)?\s*to\s+([A-Za-z0-9_/]+)(?:\s+as\s+([A-Za-z0-9_]+))?(?:\s+with\s+default\s+filter\b.*?)?\s+on\s+(.*?)(?=\bassociation\b|\binner\b|\bleft\b|\bright\b|\bcross\b|\{|$)"
    )
    _JOIN_RE = re.compile(
        r"(?is)\b((?:left\s+outer(?:\s+to\s+(?:one|many))?|right\s+outer|inner|cross)\s+join)\s+([A-Za-z0-9_/]+)(?:\s+as\s+([A-Za-z0-9_]+))?\s+on\s+(.*?)(?=\bassociation\b|\binner\b|\bleft\b|\bright\b|\bcross\b|\{|$)"
    )

    @staticmethod
    def strip_comments(ddl: str) -> str:
        """Remove // line comments, -- SQL line comments, and /* ... */ block comments while preserving string literals."""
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
            elif not in_str and (ddl[i : i + 2] == "//" or ddl[i : i + 2] == "--"):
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
            role_match = cls._DEFINE_ROLE_RE.search(cleaned)
            if role_match:
                header_text = cleaned[: role_match.start()]
                header_annotations, _ = cls._parse_annotations_block(header_text, scope="HEADER")
                return CDSViewMetadata(
                    sap_system_id=sap_system_id,
                    sap_client=sap_client,
                    cds_name=role_match.group(1).strip(),
                    ddls_name=(cds_name_hint or role_match.group(1)).upper(),
                    entity_type=CDSEntityType.ACCESS_CONTROL,
                    ddl_source=ddl_source,
                    header_annotations=header_annotations,
                    primary_source=role_match.group(2).strip(),
                    source_dependencies=[role_match.group(2).strip()],
                    authorization_behavior="#CHECK",
                )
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

        mod_kw = (def_match.group(1) or "").lower().strip()
        kind_kw = " ".join(def_match.group(2).lower().split())
        if mod_kw == "transient" or kind_kw == "projection view":
            entity_type = CDSEntityType.PROJECTION_VIEW
        elif kind_kw == "view entity":
            entity_type = CDSEntityType.VIEW_ENTITY
        else:
            entity_type = CDSEntityType.DDIC_BASED_VIEW
        entity_name = def_match.group(3).strip()

        # Locate body { ... }
        after_define = cleaned[def_match.end() :]
        select_match = cls._SELECT_FROM_RE.search(after_define)
        if re.search(r"(?is)\bas\s+projection\s+on\b", after_define):
            entity_type = CDSEntityType.PROJECTION_VIEW

        parameters: list[CDSParameterMetadata] = []
        primary_source = "UNKNOWN"
        primary_alias = ""
        from_clause_tail = ""
        projection_body = ""
        trailing_clause = ""

        if select_match:
            param_section = after_define[: select_match.start()].strip()
            param_section_wo_contract = re.sub(r"(?is)^\s*provider\s+contract\s+[A-Za-z0-9_]+\s*", "", param_section).strip()
            if param_section_wo_contract.lower().startswith("with parameters"):
                raw_params = param_section_wo_contract[len("with parameters") :].strip()
                raw_params = re.sub(r"(?is)\s+provider\s+contract\s+[A-Za-z0-9_]+\s*$", "", raw_params).strip()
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
        if trailing_clause:
            for um in re.finditer(r"(?is)\bunion(?:\s+all)?\s+select\s+from\s+([A-Za-z0-9_/]+)", trailing_clause):
                u_src = um.group(1).strip()
                if u_src and u_src not in source_deps:
                    source_deps.append(u_src)

        where_clause = None
        group_by_fields: list[str] = []
        if trailing_clause:
            where_m = re.search(r"(?is)\bwhere\b\s+(.*?)(?=\bgroup\s+by\b|\bhaving\b|\bunion\b|;|$)", trailing_clause)
            if where_m:
                where_clause = where_m.group(1).strip()
            gb_m = re.search(r"(?is)\bgroup\s+by\b\s+(.*?)(?=\bhaving\b|\bunion\b|;|$)", trailing_clause)
            if gb_m:
                group_by_fields = [x.strip() for x in cls._split_top_level_commas(gb_m.group(1)) if x.strip()]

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

            # Exposed association check (starts with _, has no dot path '.', and no operators)
            first_tok = expr.split()[0].strip() if expr.split() else ""
            if expr.startswith("_") and "." not in first_tok and not re.search(r"[()+\-*/]", expr):
                exposed_assocs.append(first_tok)
                continue

            # Virtual calculated unit element check (e.g. virtual CalcPriceUnit : dd_cds_calculated_unit)
            m_virt = re.match(r"(?is)^virtual\s+([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_.()]+)\s*$", expr)
            if m_virt:
                v_alias = m_virt.group(1).strip()
                v_type = m_virt.group(2).strip().upper()
                fields.append(
                    CDSFieldMetadata(
                        technical_name=v_alias,
                        source_entity=default_source,
                        source_field=v_alias,
                        projected_alias=v_alias,
                        abap_data_type=v_type,
                        semantic_classes=[FieldSemanticClass.UNIT_OF_MEASURE],
                        annotations=anns,
                        expression_category="VIRTUAL_CALCULATED_UNIT",
                        is_calculated=True,
                        type_verification_state=TypeVerificationState.SOURCE_PARSED,
                    )
                )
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

            if source_expr.startswith("_") and "." in source_expr and not re.search(r"[()+\-*/]", source_expr):
                # Association path expression e.g. _Customer.CustomerName
                src_entity, src_field = source_expr.split(".", 1)
                expr_category = "ASSOCIATION_PATH"
            elif re.fullmatch(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+", source_expr):
                src_entity, src_field = source_expr.split(".", 1)
                expr_category = "RENAMED" if (alias and alias.lower() != src_field.lower()) else "DIRECT"
            elif re.fullmatch(r"[A-Za-z0-9_]+", source_expr):
                src_field = source_expr
                expr_category = "RENAMED" if (alias and alias.lower() != src_field.lower()) else "DIRECT"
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
                elif low in ("aggregation.default", "defaultaggregation"):
                    val = str(ann.value).upper()
                    if val == "#SUM":
                        agg_behavior = AggregationBehavior.ADDITIVE
                        sem_classes.append(FieldSemanticClass.ADDITIVE_MEASURE)
                    elif val in ("#MIN", "#MAX", "#NONE", "#AVG", "#NOP"):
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
        if prefix.count("(") == prefix.count(")"):
            return m.group(1).strip(), prefix
        return None, expr.strip()

    @staticmethod
    def find_location(ddl_source: str, needle: str) -> tuple[int, int]:
        """Return 1-indexed (line, column) of needle inside ddl_source, or (1, 1) if not found."""
        idx = ddl_source.lower().find(needle.lower())
        if idx == -1:
            return 1, 1
        prefix = ddl_source[:idx]
        line = prefix.count("\n") + 1
        last_nl = prefix.rfind("\n")
        col = idx + 1 if last_nl == -1 else (idx - last_nl)
        return line, col

    _CDS_RESERVED_TOKENS = frozenset({
        "case", "when", "then", "else", "end", "and", "or", "not", "in", "between",
        "like", "is", "null", "initial", "true", "false", "as", "cast", "abap", "key", "virtual",
        "distinct", "preserving", "type", "element",
        "select", "from", "where", "group", "by", "having", "union", "all", "join",
        "left", "right", "inner", "outer", "cross", "on", "association", "to", "one",
        "many", "of", "exact", "zero", "with", "parameters", "provider", "contract",
        "analytical_query", "projection", "redirected", "define", "view", "entity",
        "transient", "root", "substring", "concat", "concat_with_space", "coalesce",
        "division", "currency_conversion", "unit_conversion", "dats_days_between",
        "dats_add_days", "dats_is_valid", "ratio_of", "curr_to_decfloat_amount",
        "get_numeric_value", "ndiv0", "sum", "count", "min", "max", "avg", "fltp_to_dec",
        "decimal_shift", "round", "abs", "ceil", "floor", "mod",
        # Named SQL/CDS function parameter labels (left side of `=>`)
        "amount", "source_currency", "target_currency", "exchange_rate_date",
        "exchange_rate_type", "error_handling", "client", "quantity", "source_unit",
        "target_unit", "portion", "total", "decimals", "p_mode",
        # ABAP built-in types
        "dec", "curr", "decfloat34", "decfloat16", "int1", "int2", "int4", "int8",
        "char", "numc", "dats", "tims", "cuky", "unit", "fltp", "lang", "clnt",
        "quan", "sstring", "raw", "utclong",
        # Common DDIC types
        "dd_cds_calculated_unit", "vdm_v_display_currency", "kurst",
    })

    @classmethod
    def _extract_expr_identifiers(
        cls, expr: str
    ) -> tuple[list[tuple[str, str]], list[str], list[str]]:
        """Return (qualified [(alias, field)], unqualified [ident], projection [field]) from an expression."""
        # Strip quoted strings so literals like 'SET_TO_NULL', 'X', '%' are not treated as identifiers
        no_str = re.sub(r"'[^']*'", " '' ", expr or "")
        # Strip abap.<type>(...) and dd_... type targets after 'as' inside cast(...)
        no_cast_t = re.sub(r"(?is)\bas\s+abap\.[a-z0-9_]+(?:\s*\(\s*\d+(?:\s*,\s*\d+)?\s*\))?", " ", no_str)
        # Strip named argument labels (`label =>`)
        no_named = re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*\s*=>", " ", no_cast_t)

        proj_refs: list[str] = []
        for pm in re.finditer(r"(?i)\$projection\.([A-Za-z_][A-Za-z0-9_]*)\b", no_named):
            proj_refs.append(pm.group(1))
        no_sys = re.sub(r"(?i)\$(?:parameters|session|projection)\.[A-Za-z0-9_]+\b", " ", no_named)

        qual_refs: list[tuple[str, str]] = []
        for qm in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b", no_sys):
            qual_refs.append((qm.group(1), qm.group(2)))
        no_qual = re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*\b", " ", no_sys)
        # Strip function calls before matching standalone column tokens
        no_fn_names = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", " ( ", no_qual)

        unqual_refs: list[str] = []
        for um in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", no_fn_names):
            tok = um.group(1)
            if tok.lower() in cls._CDS_RESERVED_TOKENS:
                continue
            unqual_refs.append(tok)
        return (
            list(dict.fromkeys(qual_refs)),
            list(dict.fromkeys(unqual_refs)),
            list(dict.fromkeys(proj_refs)),
        )

    @classmethod
    def extract_output_schema(
        cls,
        ddl_source: str,
        *,
        cds_name_hint: str = "",
        cds_layer: str = "",
        upstream_schemas: Optional[dict[str, Any]] = None,
        table_catalog: Optional[dict[str, dict[str, str]]] = None,
    ) -> Any:
        """Independently parse actual CDS/DCL DDL source into an ActualCDSOutputSchema contract object."""
        from app.models.contracts import ActualCDSOutputSchema, ActualFieldSchema

        cleaned = cls.strip_comments(ddl_source or "")
        parsed = cls.parse(ddl_source or "", cds_name_hint=cds_name_hint)
        up_map: dict[str, ActualCDSOutputSchema] = {}
        for k, v in (upstream_schemas or {}).items():
            if isinstance(v, ActualCDSOutputSchema):
                up_map[k.upper()] = v
            elif isinstance(v, dict):
                up_map[k.upper()] = ActualCDSOutputSchema.model_validate(v)

        tbl_cat = {str(t).upper(): {str(f).upper(): str(dt).upper() for f, dt in cols.items()} for t, cols in (table_catalog or {}).items()}
        inferred_layer = cds_layer.upper() if cds_layer else ""
        if not inferred_layer:
            if parsed.entity_type == CDSEntityType.ACCESS_CONTROL:
                inferred_layer = "DCL"
            elif parsed.entity_type == CDSEntityType.PROJECTION_VIEW or any(
                a.name.lower() == "analytics.query" and a.value is True for a in parsed.header_annotations
            ):
                inferred_layer = "CONSUMPTION"
            elif parsed.analytical_category.upper() == "#CUBE":
                inferred_layer = "CUBE"
            elif parsed.analytical_category.upper() == "#DIMENSION":
                inferred_layer = "DIMENSION"
            elif any(a.name.lower() == "objectmodel.datacategory" and str(a.value).upper() == "#TEXT" for a in parsed.header_annotations):
                inferred_layer = "TEXT"
            elif parsed.vdm_type.upper() == "#COMPOSITE":
                inferred_layer = "COMPOSITE"
            else:
                inferred_layer = "BASIC"

        if inferred_layer == "DCL":
            role_m = cls._DEFINE_ROLE_RE.search(cleaned)
            dcl_role = role_m.group(1).strip() if role_m else (cds_name_hint or parsed.cds_name)
            grant_tgt = role_m.group(2).strip() if role_m else parsed.primary_source
            incomplete_inh = bool(re.search(r"(?is)\bwhere\s+inheriting\s+conditions\s+from\s+entity\s*;", cleaned))
            inh_m = re.search(r"(?is)\bwhere\s+inheriting\s+conditions\s+from\s+entity\s+([A-Za-z0-9_/]+)\s*;", cleaned)
            inh_from = inh_m.group(1).strip() if inh_m else None
            pfcg_obj = ""
            pfcg_fields: list[str] = []
            auth_fields: list[str] = []
            pm = re.search(r"(?is)\(\s*([^)]+)\s*\)\s*=\s*aspect\s+pfcg_auth\s*\(\s*([^)]+)\s*\)", cleaned)
            if pm:
                pfcg_fields = [x.strip() for x in pm.group(1).split(",") if x.strip()]
                p_args = [x.strip() for x in pm.group(2).split(",") if x.strip()]
                if p_args:
                    pfcg_obj = p_args[0]
                    auth_fields = [a for a in p_args[1:] if "=" not in a]
            return ActualCDSOutputSchema(
                object_name=dcl_role,
                cds_layer="DCL",
                entity_type="ACCESS_CONTROL",
                primary_source=grant_tgt,
                source_dependencies=[x for x in (grant_tgt, inh_from) if x],
                dcl_role_name=dcl_role,
                dcl_grant_target=grant_tgt,
                dcl_inheriting_from=inh_from,
                dcl_incomplete_inheritance=incomplete_inh,
                dcl_pfcg_object=pfcg_obj,
                dcl_pfcg_fields=pfcg_fields,
                dcl_auth_fields=auth_fields,
                parse_warnings=list(parsed.metadata_warnings),
            )

        # Extract primary alias & parameter forwarding calls on `select from` / `projection on` and joins
        def_m = cls._DEFINE_RE.search(cleaned)
        after_def = cleaned[def_m.end() :] if def_m else cleaned
        sel_m = cls._SELECT_FROM_RE.search(after_def)
        primary_alias = (sel_m.group(3) or "").strip() if sel_m else ""
        param_calls: dict[str, dict[str, str]] = {}
        if sel_m and sel_m.group(2):
            pcall: dict[str, str] = {}
            for item in cls._split_top_level_commas(sel_m.group(2)):
                if ":" in item:
                    pk, pv = item.split(":", 1)
                    pcall[pk.strip()] = pv.strip()
            param_calls[parsed.primary_source] = pcall
        for jm in re.finditer(r"(?is)\bjoin\s+([A-Za-z0-9_/]+)\s*\(([^)]+)\)", after_def):
            j_ent = jm.group(1).strip()
            pcall_j: dict[str, str] = {}
            for item in cls._split_top_level_commas(jm.group(2)):
                if ":" in item:
                    pk, pv = item.split(":", 1)
                    pcall_j[pk.strip()] = pv.strip()
            param_calls[j_ent] = pcall_j

        # Alias -> upstream entity mapping for type & currency lineage resolution
        alias_to_entity: dict[str, str] = {}
        if parsed.primary_source and parsed.primary_source != "UNKNOWN":
            alias_to_entity[(primary_alias or parsed.primary_source).lower()] = parsed.primary_source
            alias_to_entity[parsed.primary_source.lower()] = parsed.primary_source
        for j in parsed.joins:
            alias_to_entity[(j.alias or j.target_entity).lower()] = j.target_entity

        def _lookup_upstream_field(ent_or_alias: str, fld: str) -> tuple[str, str, Optional[str]]:
            ent = alias_to_entity.get(ent_or_alias.lower(), ent_or_alias)
            ent_u = ent.upper()
            fld_u = fld.upper()
            up_s = up_map.get(ent_u)
            if up_s:
                uf = up_s.field_by_alias(fld)
                if uf:
                    return uf.inferred_data_type, uf.currency_role, uf.currency_reference
            if ent_u in tbl_cat and fld_u in tbl_cat[ent_u]:
                return tbl_cat[ent_u][fld_u], "TRANSACTION", None
            return "UNKNOWN", "UNKNOWN", None

        actual_fields: list[ActualFieldSchema] = []
        exposed_list: list[str] = []
        keys_list: list[str] = []
        curr_refs: list[str] = []
        unit_refs: list[str] = []

        # Collect fields across primary branch (plus inspect UNION branches for identifiers)
        for f in parsed.fields:
            expr = f.source_expression or f.source_field or f.projected_alias
            if f.expression_category == "VIRTUAL_CALCULATED_UNIT":
                qual, unqual, proj = ([], [], [])
            else:
                qual, unqual, proj = cls._extract_expr_identifiers(expr)
            agg_def = ""
            exc_steps: list[dict[str, Any]] = []
            is_cuky = False
            is_unit = False
            for ann in f.annotations:
                al = ann.name.lower()
                if al in ("aggregation.default", "defaultaggregation"):
                    agg_def = str(ann.value).upper()
                elif al == "semantics.currencycode" and ann.value is True:
                    is_cuky = True
                elif al == "semantics.unitofmeasure" and ann.value is True:
                    is_unit = True
                elif al == "analyticsdetails.exceptionaggregationsteps":
                    for bm in re.finditer(r"(?is)\b([A-Za-z0-9_]+)\s*:\s*([^,}\]]+)", str(ann.raw)):
                        exc_steps.append({bm.group(1).strip(): bm.group(2).strip()})

            inferred_t = f.abap_data_type if f.abap_data_type != "UNKNOWN" else "UNKNOWN"
            c_role = "UNKNOWN"
            is_conv = False
            low_e = expr.lower()
            if is_cuky:
                inferred_t = "CUKY"
                curr_refs.append(f.projected_alias)
                if "p_displaycurrency" in low_e:
                    c_role = "DISPLAY_TARGET"
                elif f.source_entity and f.source_field:
                    _, up_r, _ = _lookup_upstream_field(f.source_entity, f.source_field)
                    c_role = up_r if up_r != "UNKNOWN" else "TRANSACTION"
            elif is_unit or f.expression_category == "VIRTUAL_CALCULATED_UNIT":
                inferred_t = "UNIT" if is_unit else (f.abap_data_type or "DD_CDS_CALCULATED_UNIT")
                unit_refs.append(f.projected_alias)
            elif "currency_conversion(" in low_e:
                inferred_t = "CURR"
                c_role = "DISPLAY_CONVERTED"
                is_conv = True
            elif "dats_days_between(" in low_e:
                inferred_t = "INT4"
            elif "ratio_of(" in low_e:
                inferred_t = "DECFLOAT34"
            elif "curr_to_decfloat_amount(" in low_e:
                inferred_t = "DECFLOAT34"
            elif f.expression_category == "CASE_EXPRESSION":
                if re.search(r"'[^']*'", expr):
                    inferred_t = "CHAR"
                elif re.search(r"(?i)currency_conversion\(", expr):
                    inferred_t = "CURR"
                    c_role = "DISPLAY_CONVERTED"
                    is_conv = True
                elif re.search(r"(?i)abap\.curr\b", expr):
                    inferred_t = "CURR"
                    # Inherit currency role from referenced field if not currency_conversion
                    for qa, qf in qual:
                        _, up_r, _ = _lookup_upstream_field(qa, qf)
                        if up_r != "UNKNOWN":
                            c_role = up_r
                            break
                elif re.search(r"(?i)abap\.dec\b", expr):
                    inferred_t = "DEC"
            elif qual:
                dt, up_r, _ = _lookup_upstream_field(qual[0][0], qual[0][1])
                if inferred_t == "UNKNOWN":
                    inferred_t = dt
                c_role = up_r
                is_conv = up_r == "DISPLAY_CONVERTED"
            elif f.source_field and parsed.primary_source != "UNKNOWN":
                dt, up_r, _ = _lookup_upstream_field(parsed.primary_source, f.source_field)
                if inferred_t == "UNKNOWN":
                    inferred_t = dt
                c_role = up_r
                is_conv = up_r == "DISPLAY_CONVERTED"

            if f.is_key:
                keys_list.append(f.projected_alias)
            exposed_list.append(f.projected_alias)
            actual_fields.append(
                ActualFieldSchema(
                    alias=f.projected_alias,
                    source_entity=alias_to_entity.get((f.source_entity or "").lower(), f.source_entity),
                    source_field=f.source_field,
                    source_expression=expr,
                    referenced_qualified=qual,
                    referenced_unqualified=unqual,
                    referenced_projection_fields=proj,
                    inferred_data_type=inferred_t,
                    is_key=f.is_key,
                    is_calculated=bool(getattr(f, "is_calculated", False) or f.existing_calculation or f.expression_category not in ("DIRECT", "RENAMED")),
                    currency_reference=f.currency_reference,
                    quantity_reference=f.quantity_unit_reference,
                    currency_role=c_role,
                    is_converted_currency=is_conv,
                    is_currency_code_col=is_cuky,
                    is_unit_code_col=is_unit,
                    aggregation_default=agg_def,
                    exception_aggregation_steps=exc_steps,
                )
            )

        where_refs: list[tuple[str, str]] = []
        if parsed.where_clause:
            wq, wu, _ = cls._extract_expr_identifiers(parsed.where_clause)
            where_refs.extend(wq)
            where_refs.extend((primary_alias or parsed.primary_source, u) for u in wu)

        union_branches: list[dict[str, Any]] = []
        # Split cleaned DDL after define view ... at top-level 'union all' / 'union'
        body_after_def = cleaned[def_m.end() :] if def_m else cleaned
        raw_branches = re.split(r"(?is)\bunion(?:\s+all)?\s+(?=select\s+from\b)", body_after_def)
        _branch_sel_re = re.compile(
            r"(?is)\b(?:as\s+)?select\s+from\s+([A-Za-z0-9_/]+)(?:\s*\(([^)]*)\))?(?:\s+as\s+([A-Za-z0-9_]+))?"
        )
        if len(raw_branches) > 1:
            for b_txt in raw_branches:
                bsel = _branch_sel_re.search(b_txt)
                if not bsel:
                    continue
                b_src = bsel.group(1).strip()
                b_al = (bsel.group(3) or b_src).strip()
                rest_b = b_txt[bsel.end() :]
                bo = rest_b.find("{")
                b_from_tail = rest_b[:bo].strip() if bo != -1 else ""
                bc = cls._find_matching_brace(rest_b, bo, "{", "}") if bo != -1 else -1
                b_proj = rest_b[bo + 1 : bc].strip() if (bo != -1 and bc != -1) else ""
                b_trail = rest_b[bc + 1 :].strip() if bc != -1 else ""
                b_joins = cls._parse_joins(b_from_tail)
                b_fields, _ = cls._parse_projection_fields(b_proj, default_source=b_al)
                b_where_m = re.search(r"(?is)\bwhere\b\s+(.*?)(?=\bgroup\s+by\b|\bhaving\b|;|$)", b_trail)
                union_branches.append(
                    {
                        "primary_source": b_src,
                        "primary_alias": b_al,
                        "joins": [
                            {
                                "join_type": j.join_type,
                                "target_entity": j.target_entity,
                                "alias": j.alias or j.target_entity,
                                "on_condition": j.on_condition,
                                "qualified_refs": cls._extract_expr_identifiers(j.on_condition)[0],
                            }
                            for j in b_joins
                        ],
                        "fields": {
                            f.projected_alias: (f.source_expression or f.source_field or f.projected_alias)
                            for f in b_fields
                        },
                        "field_refs": {
                            f.projected_alias: {
                                "qualified": cls._extract_expr_identifiers(f.source_expression or f.source_field or "")[0],
                                "unqualified": cls._extract_expr_identifiers(f.source_expression or f.source_field or "")[1],
                            }
                            for f in b_fields
                        },
                        "where_clause": b_where_m.group(1).strip() if b_where_m else "",
                    }
                )

        union_cnt = max(len(union_branches), len(re.findall(r"(?is)\bunion(?:\s+all)?\s+select\s+from\b", cleaned)) + 1)
        all_src_deps = list(dict.fromkeys(
            list(parsed.source_dependencies)
            + [str(j.get("target_entity")) for b in union_branches for j in (b.get("joins") or []) if j.get("target_entity")]
        ))
        return ActualCDSOutputSchema(
            object_name=parsed.cds_name,
            cds_layer=inferred_layer,
            entity_type=parsed.entity_type.value,
            primary_source=parsed.primary_source,
            primary_alias=primary_alias,
            source_dependencies=all_src_deps,
            parameters={p.name: p.data_type for p in parsed.parameters},
            parameter_forwarding_calls=param_calls,
            joins=[
                {
                    "join_type": j.join_type,
                    "target_entity": j.target_entity,
                    "alias": j.alias or j.target_entity,
                    "on_condition": j.on_condition,
                    "qualified_refs": cls._extract_expr_identifiers(j.on_condition)[0],
                    "unqualified_refs": cls._extract_expr_identifiers(j.on_condition)[1],
                }
                for j in parsed.joins
            ],
            associations=[
                {
                    "name": a.name,
                    "target_entity": a.target_entity,
                    "cardinality": a.cardinality,
                    "on_condition": a.on_condition,
                    "qualified_refs": cls._extract_expr_identifiers(a.on_condition)[0],
                    "projection_refs": cls._extract_expr_identifiers(a.on_condition)[2],
                }
                for a in parsed.associations
            ],
            where_clause=parsed.where_clause or "",
            where_referenced_identifiers=where_refs,
            group_by_fields=list(parsed.group_by_fields),
            fields=actual_fields,
            exposed_fields=exposed_list,
            keys=keys_list,
            currency_references=list(dict.fromkeys(curr_refs)),
            unit_references=list(dict.fromkeys(unit_refs)),
            authorization_check=parsed.authorization_behavior,
            union_branches_count=union_cnt,
            union_branches=union_branches,
            parse_warnings=list(parsed.metadata_warnings),
            sap_verified=False,
        )

