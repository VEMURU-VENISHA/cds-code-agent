"""Independent Contract, Field Lineage, Join Completeness, Currency Lineage & DCL Security Validator (Phase 3.3)."""

from __future__ import annotations

import re
from typing import Any, Optional

from app.models.contracts import ActualCDSOutputSchema, CDSObjectContract


def validate_contract_and_lineage(
    schema: ActualCDSOutputSchema,
    *,
    contract: Optional[CDSObjectContract] = None,
    planned_obj: Optional[Any] = None,
    upstream_schemas: Optional[dict[str, ActualCDSOutputSchema]] = None,
    table_catalog: Optional[dict[str, set[str]]] = None,
    available_dcl_targets: Optional[set[str]] = None,
) -> list[dict[str, Any]]:
    """Return structured validation issues using ONLY parsed ActualCDSOutputSchema + upstream schemas."""
    issues: list[dict[str, Any]] = []
    up_map = {k.upper(): v for k, v in (upstream_schemas or {}).items()}
    tbl_cat = {str(k).upper(): {str(c).upper() for c in v} for k, v in (table_catalog or {}).items()}
    layer = schema.cds_layer.upper()
    name = schema.object_name

    def _add(
        stage: int,
        rule_id: str,
        desc: str,
        *,
        severity: str = "ERROR",
        root_cause: str = "",
        expected: str = "",
        needle: str = "",
        knowledge_ids: Optional[list[str]] = None,
    ) -> None:
        issues.append(
            {
                "stage_number": stage,
                "rule_id": rule_id,
                "severity": severity,
                "object_name": name,
                "description": desc,
                "root_cause": root_cause or desc,
                "expected_implementation": expected,
                "suggested_correction": expected or desc,
                "needle": needle,
                "related_knowledge_ids": knowledge_ids or [],
                "blocking": severity == "ERROR",
            }
        )

    # ---- 1. DCL Validation (Section 9) ----
    if layer == "DCL":
        if schema.dcl_incomplete_inheritance:
            _add(
                16,
                "DCL_INCOMPLETE_INHERITANCE",
                f"{name}: Invalid incomplete DCL syntax 'where inheriting conditions from entity;' (missing explicit entity name).",
                root_cause="ABAP DCL inheritance requires an explicit target entity name or approved aspect pfcg_auth(...) rule.",
                expected="Specify 'where inheriting conditions from entity <AUTHORIZED_ENTITY>;' or approved PFCG rule.",
                needle="inheriting conditions from entity;",
            )
        if schema.dcl_inheriting_from:
            inh_u = schema.dcl_inheriting_from.upper()
            known_dcl_sources = {k.upper() for k in (available_dcl_targets or set())}
            in_up = inh_u in up_map
            if not known_dcl_sources or inh_u not in known_dcl_sources:
                if not in_up or (in_up and inh_u not in known_dcl_sources):
                    auth_meta = (
                        contract.authorization_requirements
                        if contract is not None
                        else (getattr(planned_obj, "authorization_policy", None) or {})
                    )
                    verified_std = bool((auth_meta or {}).get("verified_inheritance_source", False))
                    if not verified_std:
                        _add(
                            16,
                            "DCL_UNVERIFIED_INHERITANCE_SOURCE",
                            f"{name}: Inheritance source entity '{schema.dcl_inheriting_from}' has no verified active DCL or approved authorization policy.",
                            root_cause="Inheriting from a CDS view without an active DCL or verified SAP auth source fails or creates zero enforcement.",
                            expected=f"Attach verified PFCG authorization to '{schema.dcl_inheriting_from}' or use an approved PFCG object directly.",
                            needle=schema.dcl_inheriting_from,
                        )
        if schema.dcl_pfcg_object and (contract is not None or planned_obj is not None):
            req_auth = (
                contract.authorization_requirements
                if contract is not None
                else (getattr(planned_obj, "authorization_policy", None) or {})
            ) or {}
            approved_obj = str(req_auth.get("pfcg_object") or "").strip().upper()
            if approved_obj and schema.dcl_pfcg_object.upper() != approved_obj:
                _add(
                    16,
                    "DCL_UNAPPROVED_PFCG_OBJECT",
                    f"{name}: DCL uses PFCG object '{schema.dcl_pfcg_object}', whereas approved policy specifies '{approved_obj}'.",
                    root_cause="Inventing or substituting unapproved PFCG authorization objects compromises SAP security.",
                    expected=f"Use approved PFCG object '{approved_obj}'.",
                    needle=schema.dcl_pfcg_object,
                )
            elif not approved_obj:
                _add(
                    16,
                    "DCL_INVENTED_PFCG_OBJECT",
                    f"{name}: DCL references PFCG object '{schema.dcl_pfcg_object}' without approved authorization metadata.",
                    root_cause="No PFCG authorization object was supplied or approved in authorization metadata.",
                    expected="Provide explicit PFCG authorization metadata before generating pfcg_auth rules.",
                    needle=schema.dcl_pfcg_object,
                )
        if schema.dcl_pfcg_fields and schema.dcl_grant_target:
            tgt_cube = up_map.get(schema.dcl_grant_target.upper())
            tgt_branches = list(tgt_cube.union_branches) if tgt_cube and tgt_cube.union_branches else []
            if not tgt_branches and tgt_cube and tgt_cube.primary_source:
                up_comp = up_map.get(tgt_cube.primary_source.upper())
                if up_comp and up_comp.union_branches:
                    tgt_branches = list(up_comp.union_branches)
            for af in schema.dcl_pfcg_fields:
                af_l = af.lower()
                for b in tgt_branches:
                    b_fields_low = {str(k).lower(): str(v) for k, v in (b.get("fields") or {}).items()}
                    if af_l in b_fields_low:
                        expr_s = b_fields_low[af_l].strip().lower()
                        is_blank_lit = expr_s in ("''", '""') or bool(re.match(r"^cast\s*\(\s*''\s+as\b", expr_s))
                        if is_blank_lit:
                            _add(
                                16,
                                "DCL_UNION_BRANCH_BLANK_AUTH_FIELD",
                                f"{name}: DCL authorizes on '{af}', but UNION branch from '{b.get('primary_source')}' emits blank literal '' — authorization silently drops all rows from that stream.",
                                root_cause="Applying Plant/Org DCL over a UNION ALL stream where one branch has blank auth keys removes valid valuation/fact rows.",
                                expected=f"Resolve non-blank '{af}' on branch '{b.get('primary_source')}' via verified mapping table (e.g. T001W) or align authorization scope.",
                                needle=af,
                            )
        return issues

    # ---- 2. Cube Authorization Downgrade Guard ----
    if layer == "CUBE" and schema.authorization_check.upper() in ("#NOT_ALLOWED", "#NOT_REQUIRED"):
        _add(
            16,
            "AUTH_SILENT_DOWNGRADE",
            f"Analytical Cube '{name}' downgraded @AccessControl.authorizationCheck to '{schema.authorization_check}'.",
            root_cause="Cubes must preserve @AccessControl.authorizationCheck: #CHECK rather than bypassing security.",
            expected="@AccessControl.authorizationCheck: #CHECK",
            needle=schema.authorization_check,
        )

    # ---- 3. Strict Contract Compliance (Section 2) ----
    exposed_low = {f.lower() for f in schema.exposed_fields}
    if contract:
        for req_al in contract.required_output_aliases:
            if req_al.lower() not in exposed_low:
                _add(
                    19,
                    "CTR_MISSING_REQUIRED_ALIAS",
                    f"{name}: Required contract output field/alias '{req_al}' is missing from parsed DDL (found: {schema.exposed_fields[:12]}).",
                    root_cause="Generated CDS omitted or renamed a contract-mandated field alias.",
                    expected=f"Expose '... as {req_al}'.",
                    needle=req_al,
                    knowledge_ids=["ERR_MISSING_PROJECTED_FIELD"],
                )
        if contract.strict_aliases_only and contract.required_output_aliases:
            allowed_low = {a.lower() for a in contract.required_output_aliases}
            for exp_al in schema.exposed_fields:
                if exp_al.lower() not in allowed_low:
                    _add(
                        19,
                        "CTR_INVENTED_ALIAS",
                        f"{name}: Generated unapproved/invented output alias '{exp_al}' not present in approved contract.",
                        root_cause="LLM or renderer introduced an unplanned or renamed alias.",
                        expected=f"Expose only approved aliases: {contract.required_output_aliases}.",
                        needle=exp_al,
                    )
        keys_low = {k.lower() for k in schema.keys}
        for rk in contract.keys:
            if layer == "CONSUMPTION":
                if rk.lower() not in exposed_low:
                    _add(
                        7,
                        "CTR_MISSING_KEY",
                        f"{name}: Contract analytical key dimension '{rk}' is missing from Consumption query projection.",
                        root_cause="Dropping grain dimension corrupts analytical query slice/axis grain.",
                        expected=f"Expose '... as {rk}'.",
                        needle=rk,
                    )
            elif rk.lower() not in keys_low:
                _add(
                    7,
                    "CTR_MISSING_KEY",
                    f"{name}: Contract key '{rk}' is missing or omitted 'key' keyword in parsed DDL.",
                    root_cause="Dropping grain key corrupts aggregation grain.",
                    expected=f"Declare 'key ... as {rk}'.",
                    needle=rk,
                )
        parsed_params_low = {k.lower(): v.lower() for k, v in schema.parameters.items()}
        for pk, pt in contract.parameters.items():
            if pk.lower() not in parsed_params_low:
                _add(
                    9,
                    "CTR_MISSING_PARAMETER",
                    f"{name}: Contract parameter '{pk} : {pt}' missing from parsed DDL.",
                    root_cause="Required parameter omitted.",
                    expected=f"{pk} : {pt}",
                )
        for flt in contract.business_filters:
            # Verify filter field identifier appears inside parsed WHERE clause
            fld_tok = flt.split()[0].strip().lower()
            if not schema.where_clause or fld_tok not in schema.where_clause.lower():
                _add(
                    19,
                    "CTR_MISSING_BUSINESS_FILTER",
                    f"{name}: Approved business filter 'where {flt}' is missing from parsed DDL WHERE clause.",
                    root_cause="Business exclusion/filter rule omitted in generated CDS source.",
                    expected=f"where {flt}",
                    needle=fld_tok,
                )

    # ---- 4. Field & Expression Lineage Across SELECT, JOIN ON, ASSOC ON, WHERE, & Parameter Calls (Section 3) ----
    alias_to_up_fields: dict[str, tuple[str, set[str]]] = {}
    prim = (schema.primary_source or "").upper()
    prim_al = (schema.primary_alias or schema.primary_source or "Source").lower()

    def _get_fields_for_source(src_name: str) -> Optional[set[str]]:
        su = src_name.upper()
        if su in up_map:
            return {x.lower() for x in up_map[su].exposed_fields}
        if su in tbl_cat:
            return {x.lower() for x in tbl_cat[su]}
        return None

    if prim:
        pf = _get_fields_for_source(prim)
        if pf is not None:
            alias_to_up_fields[prim_al] = (prim, pf)
            alias_to_up_fields[prim.lower()] = (prim, pf)

    for j in schema.joins:
        te = str(j.get("target_entity") or "").upper()
        ja = str(j.get("alias") or te).lower()
        tf = _get_fields_for_source(te)
        if tf is not None:
            alias_to_up_fields[ja] = (te, tf)
            alias_to_up_fields[te.lower()] = (te, tf)

    # Validate parameter forwarding calls match upstream parameter declarations
    for tgt_ent, call_map in schema.parameter_forwarding_calls.items():
        tgt_u = tgt_ent.upper()
        up_s = up_map.get(tgt_u)
        if up_s is not None:
            up_param_low = {p.lower() for p in up_s.parameters}
            for passed_p in call_map:
                if passed_p.lower() not in up_param_low:
                    _add(
                        9,
                        "PARAM_UNDECLARED_IN_UPSTREAM_CALL",
                        f"{name}: Passes parameter '{passed_p}' to '{tgt_ent}', which declares only {sorted(up_s.parameters)}.",
                        root_cause="Caller passes undeclared parameter to upstream view entity.",
                        expected=f"Declare '{passed_p}' in '{tgt_ent}' or remove undeclared parameter forwarding.",
                        needle=passed_p,
                    )

    # Validate SELECT expression qualified/unqualified/$projection refs
    prim_entry = alias_to_up_fields.get(prim_al)
    for fld in schema.fields:
        for qa, qf in fld.referenced_qualified:
            entry = alias_to_up_fields.get(qa.lower())
            if entry is not None:
                tgt_n, valid_set = entry
                if qf.lower() not in valid_set:
                    _add(
                        18,
                        "XLYR_UNKNOWN_UPSTREAM_FIELD",
                        f"{name}: Reference '{qa}.{qf}' in '{fld.alias}' does not exist in upstream '{tgt_n}' (exposed: {sorted(valid_set)[:12]}).",
                        root_cause="Invalid upstream field reference inside SELECT expression.",
                        expected=f"Use exact exposed field from '{tgt_n}'.",
                        needle=f"{qa}.{qf}",
                        knowledge_ids=["ERR_MISSING_PROJECTED_FIELD"],
                    )
        for uq in fld.referenced_unqualified:
            # Skip $projection self-targets or literals; check against primary source when single-source or bare ref
            if uq.lower() in ("$session", "$parameters"):
                continue
            if prim_entry is not None:
                tgt_n, valid_set = prim_entry
                if uq.lower() not in valid_set:
                    _add(
                        18,
                        "XLYR_UNKNOWN_UNQUALIFIED_FIELD",
                        f"{name}: Unqualified field '{uq}' inside expression for '{fld.alias}' does not exist in upstream '{tgt_n}' (exposed: {sorted(valid_set)[:12]}).",
                        root_cause="Nested expression/function references an unexposed or raw column name directly.",
                        expected=f"Expose '{uq}' in '{tgt_n}' or reference valid exposed field.",
                        needle=uq,
                        knowledge_ids=["ERR_MISSING_PROJECTED_FIELD"],
                    )
        for pref in fld.referenced_projection_fields:
            if pref.lower() not in exposed_low:
                _add(
                    18,
                    "XLYR_UNKNOWN_PROJECTION_REF",
                    f"{name}: Expression '$projection.{pref}' inside '{fld.alias}' references unprojected element '{pref}'.",
                    root_cause="$projection.<Field> target missing from projection list.",
                    expected=f"Expose '{pref}' in projection list.",
                    needle=f"$projection.{pref}",
                )

    # Validate all UNION ALL branch source references when present
    for b in schema.union_branches or []:
        b_map: dict[str, tuple[str, set[str]]] = {}
        bp = str(b.get("primary_source") or "").upper()
        ba = str(b.get("primary_alias") or bp).lower()
        bf = _get_fields_for_source(bp)
        if bp and bf is not None:
            b_map[ba] = (bp, bf)
            b_map[bp.lower()] = (bp, bf)
        for bj in b.get("joins") or []:
            bte = str(bj.get("target_entity") or "").upper()
            bja = str(bj.get("alias") or bte).lower()
            btf = _get_fields_for_source(bte)
            if btf is not None:
                b_map[bja] = (bte, btf)
                b_map[bte.lower()] = (bte, btf)
            for bqa, bqf in bj.get("qualified_refs") or []:
                be = b_map.get(bqa.lower())
                if be is not None and bqf.lower() not in be[1]:
                    _add(
                        18,
                        "XLYR_UNKNOWN_JOIN_FIELD",
                        f"{name}: UNION branch join ON reference '{bqa}.{bqf}' does not exist in '{be[0]}'.",
                        root_cause="Invalid field name in UNION branch JOIN ON condition.",
                        expected=f"Use exact exposed field of '{be[0]}'.",
                        needle=f"{bqa}.{bqf}",
                    )
        for f_al, ref_d in (b.get("field_refs") or {}).items():
            for bqa, bqf in ref_d.get("qualified") or []:
                be = b_map.get(bqa.lower())
                if be is not None and bqf.lower() not in be[1]:
                    _add(
                        18,
                        "XLYR_UNKNOWN_UPSTREAM_FIELD",
                        f"{name}: UNION branch '{bp}' reference '{bqa}.{bqf}' in '{f_al}' does not exist in '{be[0]}'.",
                        root_cause="Invalid field reference inside UNION branch SELECT list.",
                        expected=f"Use exact exposed field from '{be[0]}'.",
                        needle=f"{bqa}.{bqf}",
                    )

    # Validate JOIN ON clauses & Join Key Completeness (Sections 3 & 6) & Filter Neutralization (Phase 3.4 Section 1)
    for j in schema.joins:
        te = str(j.get("target_entity") or "")
        te_u = te.upper()
        for qa, qf in j.get("qualified_refs", []):
            entry = alias_to_up_fields.get(qa.lower())
            if entry is not None and qf.lower() not in entry[1]:
                _add(
                    18,
                    "XLYR_UNKNOWN_JOIN_FIELD",
                    f"{name}: JOIN ON reference '{qa}.{qf}' does not exist in '{entry[0]}' (exposed: {sorted(entry[1])[:12]}).",
                    root_cause="Invalid field name in JOIN ON condition.",
                    expected=f"Use exact exposed field of '{entry[0]}'.",
                    needle=f"{qa}.{qf}",
                )
        up_tgt = up_map.get(te_u)
        jtype_u = str(j.get("join_type") or "").upper()
        if up_tgt and up_tgt.where_clause and any(w in jtype_u for w in ("LEFT", "OUTER", "RIGHT")):
            comp_where_low = (schema.where_clause or "").lower()
            tgt_al_low = str(j.get("alias") or te).lower()
            has_where_guard = bool(
                comp_where_low
                and (
                    tgt_al_low in comp_where_low
                    or any(tok in comp_where_low for tok in ("fksto", "loekz", "abgru", "iscancelled", "is not null"))
                )
            )
            if not has_where_guard:
                _add(
                    18,
                    "XLYR_FILTER_NEUTRALIZED_BY_OUTER_JOIN",
                    f"{name}: {jtype_u} JOIN to filtered view '{te}' (where {up_tgt.where_clause}) neutralizes upstream exclusion filter — rows from '{schema.primary_source}' belonging to excluded '{te}' rows remain in result set!",
                    root_cause="Joining an unfiltered item/fact stream with LEFT OUTER JOIN to a WHERE-filtered header view retains excluded/cancelled items with NULL header columns.",
                    expected=f"Use INNER JOIN {te} (or repeat the exclusion WHERE filter in '{name}').",
                    needle=te,
                )
        if up_tgt and not schema.union_branches_count > 1:
            non_lang_keys = [k for k in up_tgt.keys if k.upper() not in ("MANDT", "CLIENT", "SPRAS", "LANGU")]
            on_cond_low = str(j.get("on_condition") or "").lower()
            tgt_alias_low = str(j.get("alias") or te).lower()
            if len(non_lang_keys) >= 2:
                bound = [
                    k for k in non_lang_keys
                    if re.search(rf"\b{re.escape(tgt_alias_low)}\.{re.escape(k.lower())}\b", on_cond_low)
                ]
                if len(bound) < len(non_lang_keys):
                    missing_k = [k for k in non_lang_keys if k not in bound]
                    _add(
                        8,
                        "XLYR_INCOMPLETE_JOIN_KEYS",
                        f"{name}: Join to '{te}' covers only {bound} out of target key(s) {non_lang_keys} (missing {missing_k}), causing M:N row multiplication.",
                        root_cause="Joining multi-key entity without all target grain keys multiplies rows and inflates measures.",
                        expected=f"Bind all keys {non_lang_keys} OR use separate-fact UNION ALL / pre-aggregation strategy.",
                        needle=j.get("on_condition", ""),
                    )

    # Validate ASSOCIATION ON references
    for a in schema.associations:
        te = str(a.get("target_entity") or "").upper()
        a_name = str(a.get("name") or "").lower()
        for pref in a.get("projection_refs", []):
            if pref.lower() not in exposed_low:
                _add(
                    8,
                    "ASSOC_UNKNOWN_PROJECTION_FIELD",
                    f"{name}: Association '{a.get('name')}' ON condition references unknown '$projection.{pref}'.",
                    root_cause="Association source field not in projection list.",
                    expected=f"Expose '{pref}' in projection list.",
                    needle=f"$projection.{pref}",
                )
        if te in up_map:
            t_fields = {f.lower() for f in up_map[te].exposed_fields}
            for qa, qf in a.get("qualified_refs", []):
                if qa.lower() in (a_name, te.lower()) and qf.lower() not in t_fields:
                    _add(
                        18,
                        "XLYR_UNKNOWN_ASSOC_TARGET_FIELD",
                        f"{name}: Association '{a.get('name')}' references '{qa}.{qf}', which is not exposed by '{te}'.",
                        root_cause="Invalid target field in association ON clause.",
                        expected=f"Use exact exposed field of '{te}'.",
                        needle=f"{qa}.{qf}",
                    )

    # Validate WHERE clause identifiers
    for qa, qf in schema.where_referenced_identifiers:
        entry = alias_to_up_fields.get(qa.lower())
        if entry is not None and qf.lower() not in entry[1]:
            _add(
                18,
                "XLYR_UNKNOWN_WHERE_FIELD",
                f"{name}: WHERE condition references '{qa}.{qf}' which does not exist in '{entry[0]}'.",
                root_cause="Invalid field reference in WHERE clause.",
                expected=f"Use exact field from '{entry[0]}'.",
                needle=qf,
            )

    # ---- 5. Complete Currency Lineage & Display Currency Validation (Section 4) ----
    # Verify currency_conversion() completeness inside Cube
    for fld in schema.fields:
        expr_l = fld.source_expression.lower()
        if "currency_conversion(" in expr_l:
            for req_arg in ("amount", "source_currency", "target_currency", "exchange_rate_date", "error_handling"):
                if f"{req_arg}" not in expr_l:
                    _add(
                        13,
                        "CURR_CONVERSION_MISSING_ARG",
                        f"{name}: currency_conversion() for '{fld.alias}' is missing required argument '{req_arg}'.",
                        root_cause="Incomplete currency_conversion parameter specification.",
                        expected=f"Include '{req_arg} => ...' in currency_conversion().",
                        needle=fld.alias,
                    )

    # Reject Currency Relabeling Without Conversion (e.g. assigning DisplayCurrency to WAERK amount!)
    if prim and prim in up_map:
        up_prim = up_map[prim]
        for fld in schema.fields:
            if fld.currency_reference and ("display" in fld.currency_reference.lower() or fld.currency_reference.upper() == "P_DISPLAYCURRENCY"):
                # Determine if this field is actually converted via currency_conversion() here or upstream
                up_match = None
                if fld.source_field:
                    up_match = up_prim.field_by_alias(fld.source_field)
                elif fld.referenced_qualified:
                    up_match = up_prim.field_by_alias(fld.referenced_qualified[0][1])
                if not up_match and fld.alias:
                    up_match = up_prim.field_by_alias(fld.alias)

                if not fld.is_converted_currency and up_match is not None and not up_match.is_converted_currency:
                    up_curr = up_match.currency_reference or "WAERK/source currency"
                    _add(
                        13,
                        "CURR_RELABELING_WITHOUT_CONVERSION",
                        f"{name}: Field '{fld.alias}' claims @Semantics.amount.currencyCode: '{fld.currency_reference}', but upstream '{up_match.alias}' is unconverted in '{up_curr}' (no currency_conversion).",
                        root_cause="Relabeling an unconverted transaction currency measure with DisplayCurrency produces mathematically false monetary totals.",
                        expected=f"Reference converted measure (e.g. '{up_match.alias}InDisplayCurrency') or apply currency_conversion() in Cube.",
                        needle=fld.currency_reference,
                        knowledge_ids=["SEM_CURR_DISPLAY_CONVERSION"],
                    )
            if not fld.currency_reference and layer in ("BASIC", "COMPOSITE", "CUBE", "UNION", "SNAPSHOT", "PRE_AGGREGATION"):
                up_match_c = None
                if fld.source_field:
                    up_match_c = up_prim.field_by_alias(fld.source_field)
                elif fld.referenced_qualified:
                    up_match_c = up_prim.field_by_alias(fld.referenced_qualified[0][1])
                if up_match_c is None and fld.alias:
                    up_match_c = up_prim.field_by_alias(fld.alias)
                expr_low = fld.source_expression.lower()
                if (
                    up_match_c is not None
                    and up_match_c.currency_reference
                    and "ratio_of(" not in expr_low
                    and " / " not in expr_low
                    and not ("division(" in expr_low and not fld.currency_reference)
                ):
                    _add(
                        13,
                        "CURR_MISSING_CURRENCY_REFERENCE",
                        f"{name}: Amount field '{fld.alias}' dropped @Semantics.amount.currencyCode (expected '{up_match_c.currency_reference}' from upstream '{up_match_c.alias}').",
                        root_cause="Omitting @Semantics.amount.currencyCode breaks SAP DDIC/CDS currency reference integrity.",
                        expected=f"@Semantics.amount.currencyCode: '{up_match_c.currency_reference}'",
                        needle=fld.alias,
                    )
                if (
                    up_match_c is not None
                    and up_match_c.quantity_reference
                    and not fld.quantity_reference
                    and "ratio_of(" not in expr_low
                ):
                    _add(
                        13,
                        "UNIT_MISSING_UNIT_REFERENCE",
                        f"{name}: Quantity field '{fld.alias}' dropped @Semantics.quantity.unitOfMeasure (expected '{up_match_c.quantity_reference}' from upstream '{up_match_c.alias}').",
                        root_cause="Omitting @Semantics.quantity.unitOfMeasure breaks SAP DDIC/CDS unit reference integrity.",
                        expected=f"@Semantics.quantity.unitOfMeasure: '{up_match_c.quantity_reference}'",
                        needle=fld.alias,
                    )

    # Display Currency Consistency Check across Cube & Query KPIs
    has_display_conv_in_schema = any(f.is_converted_currency for f in schema.fields) or any(
        f.alias.lower() == "displaycurrency" for f in schema.fields
    )
    if layer in ("CUBE", "CONSUMPTION") and has_display_conv_in_schema:
        # Check period/display KPIs do not silently stay in transaction currency when DisplayCurrency reporting is active
        if layer == "CUBE" and any(f.is_converted_currency for f in schema.fields):
            for f in schema.fields:
                al = f.alias.lower()
                if any(p in al for p in ("currentyear", "previousyear", "prioryear", "ytd")) and not f.is_converted_currency and f.currency_reference:
                    _add(
                        13,
                        "CURR_DISPLAY_INCONSISTENCY",
                        f"{name}: Period measure '{f.alias}' remains in '{f.currency_reference}' instead of converted 'DisplayCurrency' while Cube computes display-currency revenue.",
                        root_cause="Summing unconverted transaction amounts across years under display-currency reporting produces wrong YoY growth.",
                        expected=f"Wrap period measure '{f.alias}' with currency_conversion(...) and @Semantics.amount.currencyCode: 'DisplayCurrency'.",
                        needle=f.alias,
                    )
        if layer == "CONSUMPTION" and prim in up_map:
            up_cube = up_map[prim]
            conv_cube_fields = [f for f in up_cube.fields if f.is_converted_currency]
            if conv_cube_fields:
                for f in schema.fields:
                    al = f.alias.lower()
                    if any(k in al for k in ("averageinvoicevalue", "averagesellingprice")):
                        for unqual_ref in f.referenced_unqualified + f.referenced_projection_fields:
                            ref_in_cube = up_cube.field_by_alias(unqual_ref)
                            if ref_in_cube and ref_in_cube.currency_reference and not ref_in_cube.is_converted_currency:
                                    _add(
                                    13,
                                    "CURR_DISPLAY_INCONSISTENCY",
                                    f"{name}: KPI '{f.alias}' uses unconverted measure '{unqual_ref}' ({ref_in_cube.currency_reference}) instead of converted DisplayCurrency measure.",
                                    root_cause="Display-currency query mixes unconverted transaction revenue in ratios (AverageInvoiceValue/AverageSellingPrice).",
                                    expected=f"Use converted Cube measure '{conv_cube_fields[0].alias}' inside '{f.alias}'.",
                                    needle=unqual_ref,
                                )

    # ---- 6. Semantics Target Type Integrity (Currency vs Calculated Unit) ----
    for fld in schema.fields:
        if fld.currency_reference:
            c_tgt = schema.field_by_alias(fld.currency_reference)
            if (
                c_tgt is not None
                and not c_tgt.is_currency_code_col
                and (
                    c_tgt.inferred_data_type in ("UNIT", "CALC_UNIT", "DD_CDS_CALCULATED_UNIT", "QUAN")
                    or c_tgt.is_unit_code_col
                    or ("calc" in c_tgt.alias.lower() and "unit" in c_tgt.alias.lower())
                )
            ):
                _add(
                    13,
                    "SEM_CURRENCY_UNIT_TARGET_MISMATCH",
                    f"{name}: Field '{fld.alias}' uses @Semantics.amount.currencyCode: '{fld.currency_reference}', which is '{c_tgt.inferred_data_type}' rather than CUKY.",
                    root_cause="Calculated unit / dd_cds_calculated_unit / UNIT elements must use @Semantics.quantity.unitOfMeasure, not @Semantics.amount.currencyCode.",
                    expected=f"@Semantics.quantity.unitOfMeasure: '{fld.currency_reference}' (for calculated currency/unit ratio) or @Semantics.amount.currencyCode: 'DisplayCurrency'.",
                    needle=fld.currency_reference,
                )
        if fld.quantity_reference:
            q_tgt = schema.field_by_alias(fld.quantity_reference)
            if q_tgt is not None and q_tgt.is_currency_code_col and q_tgt.inferred_data_type == "CUKY":
                _add(
                    13,
                    "SEM_CURRENCY_UNIT_TARGET_MISMATCH",
                    f"{name}: Field '{fld.alias}' binds @Semantics.quantity.unitOfMeasure to currency code '{fld.quantity_reference}'.",
                    root_cause="UNIT reference points to a CUKY column.",
                    expected="Bind @Semantics.quantity.unitOfMeasure to UNIT or dd_cds_calculated_unit element.",
                    needle=fld.quantity_reference,
                )

    # ---- 7. Non-additive day count / overdue days SUM guard ----
    if layer in ("CUBE", "CONSUMPTION"):
        for fld in schema.fields:
            al = fld.alias.lower()
            if al in ("daysoverdue", "overduedays") and fld.aggregation_default == "#SUM":
                _add(
                    12,
                    "AGG_SUM_ON_NON_ADDITIVE_DAYS",
                    f"{name}: Non-additive duration '{fld.alias}' must not use @Aggregation.default: #SUM (summing overdue days across documents is misleading).",
                    root_cause="Summing day differences across documents inflates overdue duration.",
                    expected="@Aggregation.default: #NONE (or #MAX/#AVG / query attribute)",
                    needle=fld.alias,
                )

    # ---- 8. Grain-Incompatible Cross-UNION Ratio Guard (Section 2) ----
    if layer == "CONSUMPTION" and prim in up_map:
        up_cube = up_map[prim]
        union_src = up_cube if up_cube.union_branches else (
            up_map.get((up_cube.primary_source or "").upper()) if up_cube.primary_source else None
        )
        if union_src and len(union_src.union_branches) >= 2:
            # Map each measure alias -> set of UNION branch indices where it has non-zero source mapping
            def _is_zero_lit(e: str) -> bool:
                el = (e or "").strip().lower()
                return bool(re.match(r"^(?:0(?:\.0+)?|cast\s*\(\s*0(?:\.0+)?\s+as\b)", el))

            def _is_blank_lit(e: str) -> bool:
                el = (e or "").strip().lower()
                return el in ("''", '""') or bool(re.match(r"^cast\s*\(\s*''\s+as\b", el))

            meas_branches: dict[str, set[int]] = {}
            blank_dim_branches: dict[str, set[int]] = {}
            for idx, b in enumerate(union_src.union_branches):
                for al_b, ex_b in (b.get("fields") or {}).items():
                    if not _is_zero_lit(ex_b) and not _is_blank_lit(ex_b):
                        meas_branches.setdefault(al_b.lower(), set()).add(idx)
                    elif _is_blank_lit(ex_b):
                        blank_dim_branches.setdefault(al_b.lower(), set()).add(idx)

            exposed_dims_low = {f.alias.lower() for f in schema.fields}
            disjoint_dims = {d for d, bset in blank_dim_branches.items() if d in exposed_dims_low and 0 < len(bset) < len(union_src.union_branches)}
            for fld in schema.fields:
                el = fld.source_expression.lower()
                if ("ratio_of(" in el or "division(" in el or " / " in el) and len(fld.referenced_unqualified) >= 2:
                    active_sets = [
                        (ref, meas_branches[ref.lower()])
                        for ref in fld.referenced_unqualified
                        if ref.lower() in meas_branches
                    ]
                    if len(active_sets) >= 2:
                        shared_branches = set.intersection(*(s for _, s in active_sets))
                        if not shared_branches and disjoint_dims:
                            r_names = [r for r, _ in active_sets]
                            _add(
                                8,
                                "GRAIN_INCOMPATIBLE_RATIO_ACROSS_UNION",
                                f"{name}: Ratio KPI '{fld.alias}' divides '{r_names[0]}' and '{r_names[1]}' from disjoint UNION branches across incompatible grain dimensions {sorted(disjoint_dims)}.",
                                root_cause="Dividing valuation-area StockValue by storage-location StockQuantity across mismatched UNION ALL branches violates analytical grain compatibility.",
                                expected="Compute ratio using same-grain measures (e.g. MBEW.StockValue / MBEW.ValuatedStockQuantity) or remove cross-grain ratio from mixed-grain UNION.",
                                needle=fld.alias,
                            )

    return issues
