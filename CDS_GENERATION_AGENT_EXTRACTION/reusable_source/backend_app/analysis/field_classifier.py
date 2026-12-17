"""Multi-evidence analytical field classification and verified symbol table construction."""

import re
from typing import Any

from app.models.cds import CDSFieldMetadata, CDSViewMetadata, FieldSymbolTable, SymbolTableEntry
from app.models.common import (
    AggregationBehavior,
    AnalyticalRole,
    FieldSemanticClass,
    TypeVerificationState,
)


class FieldClassifier:
    """Classifies CDS fields using strict evidence hierarchy without name-heuristic misclassification."""

    _STRING_OR_CODE_TYPES = {"CHAR", "SSTRING", "STRING", "NUMC", "CLNT", "LANG", "RAW", "LCHR"}
    _NUMERIC_TYPES = {"CURR", "QUAN", "DEC", "DECFLOAT16", "DECFLOAT34", "INT1", "INT2", "INT4", "INT8", "FLTP"}
    _DATE_TIME_TYPES = {"DATS", "TIMS", "UTCLONG", "TIMESTAMP", "TIMESTAMPL"}

    _TECHNICAL_TOKENS = {
        "mandt", "client", "etag", "lastchangeddatetime", "creationdatetime",
        "creationtime", "createdbyuser", "lastchangedbyuser", "sapuuid", "uuid",
        "technicalobject", "changeindicator",
    }

    _TIME_DIMENSION_TOKENS = {
        "date", "dat", "datum", "time", "tim", "uzeit", "year", "fiscalyear",
        "calendaryear", "period", "fiscalperiod", "month", "calendarmonth",
        "quarter", "calendarquarter", "week", "calendarweek", "day", "fiscalyearperiod",
    }

    # Explicit categorical / organizational / master / document identifier tokens.
    # Always evaluated STRICTLY BEFORE additive measure heuristics so fields like
    # SalesOrganization, BillingType, PurchasingGroup, DocumentNumber never get SUM.
    _CATEGORICAL_DIMENSION_TOKENS = {
        "organization", "org", "company", "code", "channel", "division",
        "office", "group", "plant", "storage", "storagelocation", "location",
        "customer", "supplier", "vendor", "material", "product", "hierarchy",
        "profitcenter", "costcenter", "center", "partner", "businesspartner",
        "document", "documenttype", "billingtype", "ordertype", "type",
        "category", "status", "class", "indicator", "flag", "number", "num",
        "no", "id", "identifier", "key", "item", "line", "soldtoparty",
        "shiptoparty", "billtoparty", "payerparty", "country", "region",
        "city", "district", "incoterms", "method", "term", "terms", "mode",
        "priority", "segment", "area", "controllingarea", "salesdistrict",
        "language", "lang", "sequence", "seq", "tier", "grade", "level",
    }

    _NON_ADDITIVE_TOKENS = {
        "ratio", "percent", "percentage", "pct", "margin", "share",
        "exchangerate", "rate", "factor", "index", "multiplier",
        "unitprice", "netprice", "price", "average", "avg",
    }
    _SEMI_ADDITIVE_TOKENS = {
        "balance", "stock", "inventoryquantity", "onhand", "openingbalance", "closingbalance",
    }
    _DISTINCT_COUNT_TOKENS = {"distinctcount", "uniquecount"}
    _COUNT_TOKENS = {"count", "counter", "hits"}
    _MONETARY_MEASURE_TOKENS = {
        "amount", "amt", "revenue", "cost", "value", "netvalue", "grossvalue",
        "subtotal", "tax", "discount", "surcharge", "profit", "freight", "total", "sales",
    }
    _QUANTITY_MEASURE_TOKENS = {"quantity", "qty", "quan", "weight", "volume"}
    _CURRENCY_CODE_TOKENS = {"currency", "curr", "waers", "waerk", "cuky"}
    _UNIT_TOKENS = {"unit", "uom", "meins", "vrkme"}

    # Authoritative SAP DDIC Data Element / Domain mappings
    _DDIC_CATEGORICAL_ELEMENTS = {
        "VKORG", "BUKRS", "VTWEG", "SPART", "VKBUR", "VKGRP",
        "EKORG", "EKGRP", "WERKS_D", "WERKS", "LGORT_D", "LGORT",
        "KUNNR", "KUNAG", "LIFNR", "MATNR", "MATNR_D", "PRODH_D", "PRODH",
        "PRCTR", "KOSTL", "BU_PARTNER", "PARTNER", "VBELN", "VBELN_VF",
        "VBELN_VA", "EBELN", "EBELP", "POSNR", "AUART", "FKART", "BSART",
        "BELNR_D", "BUZEI", "STATU", "STATV", "GBSTK", "KURST", "SPRAS",
    }
    _DDIC_TIME_ELEMENTS = {"GJAHR", "MONAT", "POPER", "FKDAT", "BUDAT", "BLDAT", "AEDAT", "ERDAT", "DATAB", "DATBI"}
    _DDIC_CURRENCY_ELEMENTS = {"WAERS", "WAERK", "HWAER"}
    _DDIC_UNIT_ELEMENTS = {"MEINS", "VRKME", "BPRME", "GEWEI", "VOLEH"}
    _DDIC_MONETARY_ELEMENTS = {"NETWR", "NETWR_AK", "NETWR_AP", "WAVWR", "MWSBP", "BRTWR", "DMBTR", "WRBTR", "HSL", "WSL"}
    _DDIC_QUANTITY_ELEMENTS = {"FKIMG", "MENGE_D", "KWMENG", "LSMENG", "NTGEW", "BRGEW", "VOLUM"}
    _DDIC_NON_ADDITIVE_ELEMENTS = {"UKURS", "KBETR", "KPEIN", "NETPR"}
    _DDIC_TECHNICAL_ELEMENTS = {"MANDT"}

    @staticmethod
    def _tokenize(name: str) -> list[str]:
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", name)
        return [p.lower() for p in parts if p]

    @classmethod
    def classify_field_detailed(
        cls,
        field: CDSFieldMetadata,
        business_context: str = "",
    ) -> dict[str, Any]:
        """Classify field using strict 8-level evidence hierarchy and conflict detection."""
        classes = list(field.semantic_classes)
        agg = field.aggregation_behavior
        alias = field.projected_alias
        alias_low = alias.lower()
        tokens = cls._tokenize(alias)
        token_set = set(tokens)
        dtype = (field.abap_data_type or "UNKNOWN").upper()
        dtype_verified = field.type_verification in (
            TypeVerificationState.SAP_VERIFIED,
            TypeVerificationState.SOURCE_PARSED,
        )
        delem = (field.ddic_data_element or "UNKNOWN").upper()
        dom = (field.domain or "UNKNOWN").upper()
        de_verified = field.data_element_verification == TypeVerificationState.SAP_VERIFIED
        ann_map = {a.name.lower(): a.value for a in field.annotations}

        evidence: list[str] = []
        conflicts: list[str] = []
        needs_review = False
        subtype = "NOT_APPLICABLE"

        # 0. Text & Association roles from explicit DDL structure/annotations
        if field.expression_category == "ASSOCIATION_PATH":
            evidence.append("Expression is association path navigation.")

        is_text_ann = bool(ann_map.get("semantics.text") is True or ann_map.get("semantics.language") is True)
        if is_text_ann:
            evidence.append("1. Explicit CDS annotation: @Semantics.text / @Semantics.language.")
            if FieldSemanticClass.TEXT not in classes:
                classes.append(FieldSemanticClass.TEXT)
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.TEXT,
                "measure_subtype": "NOT_APPLICABLE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        # Check explicit aggregation annotation from DDL (level 2 evidence)
        explicit_agg_val = (
            ann_map.get("aggregation.default")
            or ann_map.get("defaultaggregation")
        )
        explicit_agg_str = str(explicit_agg_val).upper() if explicit_agg_val is not None else ""

        # Check 1: Explicit @Semantics currencyCode / unitOfMeasure
        if ann_map.get("semantics.currencycode") is True or (dtype_verified and dtype == "CUKY") or delem in cls._DDIC_CURRENCY_ELEMENTS:
            if FieldSemanticClass.CURRENCY_CODE not in classes:
                classes.append(FieldSemanticClass.CURRENCY_CODE)
            evidence.append("1/3. Verified currency key semantics (CUKY / @Semantics.currencyCode).")
            if explicit_agg_str == "#SUM":
                conflicts.append(f"Conflict on '{alias}': currency code cannot carry #SUM aggregation.")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.CURRENCY_CODE,
                "measure_subtype": "IDENTIFIER",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": bool(conflicts),
            }

        if ann_map.get("semantics.unitofmeasure") is True or (dtype_verified and dtype == "UNIT") or delem in cls._DDIC_UNIT_ELEMENTS:
            if FieldSemanticClass.UNIT_OF_MEASURE not in classes:
                classes.append(FieldSemanticClass.UNIT_OF_MEASURE)
            evidence.append("1/3. Verified unit of measure semantics (UNIT / @Semantics.unitOfMeasure).")
            if explicit_agg_str == "#SUM":
                conflicts.append(f"Conflict on '{alias}': unit code cannot carry #SUM aggregation.")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.UNIT_OF_MEASURE,
                "measure_subtype": "IDENTIFIER",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": bool(conflicts),
            }

        # Check 3: Verified non-measure ABAP types (DATS/TIMS, CLNT, CHAR/NUMC) - STRICT precedence over name!
        if dtype_verified and dtype == "CLNT" or delem in cls._DDIC_TECHNICAL_ELEMENTS or alias_low in cls._TECHNICAL_TOKENS:
            if FieldSemanticClass.TECHNICAL_FIELD not in classes:
                classes.append(FieldSemanticClass.TECHNICAL_FIELD)
            evidence.append(f"3/4. Technical client/audit field (type={dtype}, delem={delem}).")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.TECHNICAL_FIELD,
                "measure_subtype": "NOT_APPLICABLE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        has_time_sem = any(
            k.startswith(("semantics.businessdate", "semantics.systemdate", "semantics.calendar", "semantics.fiscal"))
            for k in ann_map
        )
        if (
            has_time_sem
            or (dtype_verified and dtype in cls._DATE_TIME_TYPES)
            or delem in cls._DDIC_TIME_ELEMENTS
        ):
            if FieldSemanticClass.DATE not in classes and ("date" in alias_low or dtype == "DATS"):
                classes.append(FieldSemanticClass.DATE)
            elif FieldSemanticClass.TIME not in classes and ("time" in alias_low or dtype == "TIMS"):
                classes.append(FieldSemanticClass.TIME)
            if "fiscal" in alias_low or delem in ("GJAHR", "MONAT"):
                classes.append(FieldSemanticClass.FISCAL_DIMENSION)
            else:
                classes.append(FieldSemanticClass.CALENDAR_DIMENSION)
            evidence.append(f"1/3/4. Time dimension evidence (type={dtype}, delem={delem}, sem={has_time_sem}).")
            if explicit_agg_str == "#SUM":
                conflicts.append(f"Conflict on '{alias}': date/time field cannot carry #SUM aggregation.")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.KEY if field.is_key else AnalyticalRole.TIME_DIMENSION,
                "measure_subtype": "NOT_APPLICABLE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": bool(conflicts),
            }

        # Check verified STRING/CHAR/NUMC before any measure hints — categorical codes are NEVER additive measures
        is_verified_string_type = dtype_verified and dtype in cls._STRING_OR_CODE_TYPES
        if is_verified_string_type:
            evidence.append(f"3. Verified non-numeric ABAP type '{dtype}' prohibits additive aggregation.")
            if field.currency_reference or field.quantity_unit_reference or explicit_agg_str == "#SUM":
                conflicts.append(
                    f"Conflict on '{alias}': ABAP type '{dtype}' contradicts monetary/quantity/SUM annotation."
                )
            if token_set & cls._TIME_DIMENSION_TOKENS:
                classes.append(
                    FieldSemanticClass.FISCAL_DIMENSION if "fiscal" in alias_low else FieldSemanticClass.CALENDAR_DIMENSION
                )
                role = AnalyticalRole.KEY if field.is_key else AnalyticalRole.TIME_DIMENSION
            elif field.is_key:
                classes.extend([FieldSemanticClass.KEY, FieldSemanticClass.IDENTIFIER])
                role = AnalyticalRole.KEY
            else:
                classes.append(FieldSemanticClass.DIMENSION)
                role = AnalyticalRole.DIMENSION
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": role,
                "measure_subtype": "CATEGORICAL_CODE" if not field.is_key else "IDENTIFIER",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": bool(conflicts),
            }

        # Check 4/5/6: DDIC categorical elements, Source Key, or Foreign-Key Association
        is_ddic_categorical = (delem in cls._DDIC_CATEGORICAL_ELEMENTS) or (dom in cls._DDIC_CATEGORICAL_ELEMENTS)
        has_fk_or_text = bool(field.foreign_key_association or field.text_reference)
        if is_ddic_categorical or field.is_key or has_fk_or_text:
            if field.is_key:
                classes.append(FieldSemanticClass.KEY)
                evidence.append("5. Source DDL key defines transactional grain (non-additive).")
                role = AnalyticalRole.KEY
                subtype = "IDENTIFIER"
            else:
                classes.append(FieldSemanticClass.DIMENSION)
                if is_ddic_categorical:
                    evidence.append(f"4. Verified DDIC categorical element/domain ({delem}/{dom}).")
                if has_fk_or_text:
                    evidence.append(
                        f"6. Foreign-key/text association ({field.foreign_key_association or field.text_reference}) marks Dimension."
                    )
                role = AnalyticalRole.TIME_DIMENSION if (token_set & cls._TIME_DIMENSION_TOKENS) else AnalyticalRole.DIMENSION
                subtype = "CATEGORICAL_CODE"

            if field.currency_reference or field.quantity_unit_reference or explicit_agg_str == "#SUM":
                conflicts.append(
                    f"Conflict on '{alias}': key/FK/categorical DDIC metadata ({delem}) contradicts additive measure."
                )
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": role,
                "measure_subtype": subtype,
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": bool(conflicts),
            }

        # Check 1b & 3b: Non-additive subtypes BEFORE additive amount/quantity check!
        # Covers Exchange Rates, Unit Prices (e.g. NetPriceAmount), Percentages, Ratios, Balances.
        is_exchange_rate = (
            "exchangerate" in alias_low
            or delem in ("UKURS",)
            or ("rate" in token_set and ("exchange" in token_set or "fx" in token_set or "tax" in token_set or "interest" in token_set))
        )
        is_unit_price = (
            "unitprice" in alias_low
            or "netprice" in alias_low
            or "price" in token_set
            or delem in ("KBETR", "KPEIN", "NETPR")
        )
        is_pct_or_ratio = bool(
            token_set & {"ratio", "percent", "percentage", "pct", "margin", "share", "factor", "index", "multiplier"}
        )
        is_semi_additive = bool(token_set & cls._SEMI_ADDITIVE_TOKENS)
        is_distinct_cnt = bool(token_set & cls._DISTINCT_COUNT_TOKENS)
        is_count = bool(token_set & cls._COUNT_TOKENS) and not (token_set & cls._CATEGORICAL_DIMENSION_TOKENS)

        if is_exchange_rate or is_unit_price or is_pct_or_ratio:
            subtype = (
                "EXCHANGE_RATE" if is_exchange_rate
                else ("UNIT_PRICE" if is_unit_price else ("PERCENTAGE" if ("pct" in alias_low or "percent" in alias_low) else "RATIO"))
            )
            classes.append(FieldSemanticClass.NON_ADDITIVE_MEASURE)
            evidence.append(f"3/4/7. Identified {subtype} semantics; must NOT receive default #SUM aggregation.")
            if explicit_agg_str == "#SUM":
                conflicts.append(f"Conflict on '{alias}': {subtype} must not be summed with #SUM.")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NON_ADDITIVE,
                "analytical_role": AnalyticalRole.MEASURE,
                "measure_subtype": subtype,
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": True,
            }

        if is_semi_additive:
            classes.append(FieldSemanticClass.SEMI_ADDITIVE_MEASURE)
            evidence.append("7/8. Identified semi-additive stock/balance measure; do not blindly apply #SUM.")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.SEMI_ADDITIVE,
                "analytical_role": AnalyticalRole.MEASURE,
                "measure_subtype": "BALANCE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": True,
            }

        # Check 1c / 3 / 4: Verified Monetary or Quantity Measures (annotations, CURR/QUAN type, or verified DDIC element)
        if field.currency_reference or (dtype_verified and dtype == "CURR") or delem in cls._DDIC_MONETARY_ELEMENTS:
            classes.extend([FieldSemanticClass.MONETARY_AMOUNT, FieldSemanticClass.ADDITIVE_MEASURE])
            evidence.append(
                f"1/3/4. Verified monetary amount (type={dtype}, delem={delem}, currency_ref={field.currency_reference})."
            )
            resolved_agg = AggregationBehavior.NONE if explicit_agg_str == "#NONE" else AggregationBehavior.ADDITIVE
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": resolved_agg,
                "analytical_role": AnalyticalRole.MEASURE,
                "measure_subtype": "ADDITIVE" if resolved_agg == AggregationBehavior.ADDITIVE else "NON_ADDITIVE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        if field.quantity_unit_reference or (dtype_verified and dtype == "QUAN") or delem in cls._DDIC_QUANTITY_ELEMENTS:
            classes.extend([FieldSemanticClass.QUANTITY, FieldSemanticClass.ADDITIVE_MEASURE])
            evidence.append(
                f"1/3/4. Verified quantity measure (type={dtype}, delem={delem}, unit_ref={field.quantity_unit_reference})."
            )
            resolved_agg = AggregationBehavior.NONE if explicit_agg_str == "#NONE" else AggregationBehavior.ADDITIVE
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": resolved_agg,
                "analytical_role": AnalyticalRole.MEASURE,
                "measure_subtype": "ADDITIVE" if resolved_agg == AggregationBehavior.ADDITIVE else "NON_ADDITIVE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        # Check 8 (Secondary Evidence ONLY): Time & Categorical hints BEFORE any measure keyword!
        if token_set & cls._TIME_DIMENSION_TOKENS:
            classes.append(
                FieldSemanticClass.FISCAL_DIMENSION if "fiscal" in alias_low else FieldSemanticClass.CALENDAR_DIMENSION
            )
            evidence.append(f"8. Categorical time/period token classification ({sorted(token_set & cls._TIME_DIMENSION_TOKENS)}).")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.TIME_DIMENSION,
                "measure_subtype": "NOT_APPLICABLE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        if (token_set & cls._CATEGORICAL_DIMENSION_TOKENS) or (
            any(h in alias_low for h in ("organization", "companycode", "distributionchannel", "producthierarchy", "profitcenter", "costcenter", "businesspartner", "storagelocation", "documentnumber", "itemnumber", "statuscode"))
        ):
            classes.append(FieldSemanticClass.DIMENSION)
            if token_set & {"number", "num", "no", "id", "identifier", "key"}:
                classes.append(FieldSemanticClass.IDENTIFIER)
            evidence.append(
                f"8. Categorical dimension/identifier classification ({sorted(token_set & cls._CATEGORICAL_DIMENSION_TOKENS)})."
            )
            if explicit_agg_str == "#SUM":
                conflicts.append(f"Conflict on '{alias}': categorical dimension carries #SUM annotation.")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.DIMENSION,
                "measure_subtype": "CATEGORICAL_CODE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": bool(conflicts),
            }

        if (token_set & cls._CURRENCY_CODE_TOKENS) and not (token_set & cls._MONETARY_MEASURE_TOKENS):
            classes.append(FieldSemanticClass.CURRENCY_CODE)
            evidence.append("8. Currency code name heuristic (secondary).")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.CURRENCY_CODE,
                "measure_subtype": "IDENTIFIER",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        if (token_set & cls._UNIT_TOKENS) and (
            alias_low.endswith(("unit", "uom", "unitofmeasure"))
            or not (token_set & cls._QUANTITY_MEASURE_TOKENS)
        ):
            classes.append(FieldSemanticClass.UNIT_OF_MEASURE)
            evidence.append("8. Unit of measure name heuristic (secondary).")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.UNIT_OF_MEASURE,
                "measure_subtype": "IDENTIFIER",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": False,
            }

        # Distinct count
        if is_distinct_cnt:
            classes.append(FieldSemanticClass.NON_ADDITIVE_MEASURE)
            evidence.append("8. Distinct count measure (not summed via #SUM).")
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.DISTINCT_COUNT,
                "analytical_role": AnalyticalRole.MEASURE,
                "measure_subtype": "DISTINCT_COUNT",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": True,
            }

        # Generic measure / numeric tokens alone NEVER authorize #SUM or MONETARY_AMOUNT!
        # Require explicit @Aggregation.default: #SUM (with non-categorical type) or verified DDIC/semantic evidence.
        if dtype_verified and dtype in cls._NUMERIC_TYPES:
            if explicit_agg_str == "#SUM":
                classes.append(FieldSemanticClass.ADDITIVE_MEASURE)
                evidence.append("2/3. Numeric type with explicit @Aggregation.default: #SUM in source.")
                return {
                    "semantic_classes": list(dict.fromkeys(classes)),
                    "aggregation_behavior": AggregationBehavior.ADDITIVE,
                    "analytical_role": AnalyticalRole.MEASURE,
                    "measure_subtype": "ADDITIVE_NON_MONETARY",
                    "evidence": evidence,
                    "conflicts": conflicts,
                    "needs_review": False,
                }
            # Numeric without currency/unit/DDIC measure element/explicit #SUM -> NEVER auto-summed!
            evidence.append(
                f"3/8. Numeric ABAP type '{dtype}' without @Semantics.*, CURR/QUAN, DDIC measure backing, or explicit #SUM; requires analytical review."
            )
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.UNKNOWN,
                "measure_subtype": "UNCONFIRMED_NUMERIC",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": True,
            }

        # Unresolved type or generic unverified noun (value/number/count/total/sales/cost/amount/quantity) without backing
        if dtype == "UNKNOWN" or (token_set & (cls._MONETARY_MEASURE_TOKENS | cls._QUANTITY_MEASURE_TOKENS | cls._COUNT_TOKENS)):
            evidence.append(
                "8. Generic token or unresolved ABAP type without verified DDIC/semantic/aggregation backing; remains UNKNOWN for review."
            )
            return {
                "semantic_classes": list(dict.fromkeys(classes)),
                "aggregation_behavior": AggregationBehavior.NONE,
                "analytical_role": AnalyticalRole.DIMENSION if de_verified else AnalyticalRole.UNKNOWN,
                "measure_subtype": "NOT_APPLICABLE",
                "evidence": evidence,
                "conflicts": conflicts,
                "needs_review": True,
            }

        if FieldSemanticClass.TEXT not in classes and FieldSemanticClass.DIMENSION not in classes:
            classes.append(FieldSemanticClass.DIMENSION)
        evidence.append("Default conservative dimension classification (no additive measure evidence).")
        return {
            "semantic_classes": list(dict.fromkeys(classes)),
            "aggregation_behavior": AggregationBehavior.NONE,
            "analytical_role": AnalyticalRole.DIMENSION,
            "measure_subtype": "NOT_APPLICABLE",
            "evidence": evidence,
            "conflicts": conflicts,
            "needs_review": False,
        }

    @classmethod
    def classify_field(cls, field: CDSFieldMetadata) -> tuple[list[FieldSemanticClass], AggregationBehavior]:
        """Backward-compatible wrapper returning (semantic_classes, aggregation_behavior)."""
        res = cls.classify_field_detailed(field)
        return res["semantic_classes"], res["aggregation_behavior"]

    @classmethod
    def build_symbol_table(
        cls, metadata: CDSViewMetadata, business_context: str = ""
    ) -> FieldSymbolTable:
        """Build a verified symbol table from extracted CDSViewMetadata with per-property provenance."""
        entries: dict[str, SymbolTableEntry] = {}
        currency_fields: list[str] = []
        unit_fields: list[str] = []
        warnings: list[str] = []

        for field in metadata.fields:
            det = cls.classify_field_detailed(field, business_context=business_context)
            sem_classes: list[FieldSemanticClass] = det["semantic_classes"]
            agg: AggregationBehavior = det["aggregation_behavior"]
            role: AnalyticalRole = det["analytical_role"]
            conflicts: list[str] = det["conflicts"]

            resolved_type = field.abap_data_type
            type_verif = field.type_verification

            if resolved_type != "UNKNOWN" and type_verif == TypeVerificationState.UNKNOWN:
                type_verif = TypeVerificationState.SOURCE_PARSED

            if resolved_type == "UNKNOWN" and type_verif != TypeVerificationState.SAP_VERIFIED:
                if FieldSemanticClass.CURRENCY_CODE in sem_classes and (
                    field.annotations and any(a.name.lower() == "semantics.currencycode" for a in field.annotations)
                ):
                    resolved_type = "CUKY"
                    type_verif = TypeVerificationState.SEMANTIC_INFERRED
                elif FieldSemanticClass.UNIT_OF_MEASURE in sem_classes and (
                    field.annotations and any(a.name.lower() == "semantics.unitofmeasure" for a in field.annotations)
                ):
                    resolved_type = "UNIT"
                    type_verif = TypeVerificationState.SEMANTIC_INFERRED
                elif field.currency_reference:
                    resolved_type = "CURR"
                    type_verif = TypeVerificationState.SEMANTIC_INFERRED
                elif field.quantity_unit_reference:
                    resolved_type = "QUAN"
                    type_verif = TypeVerificationState.SEMANTIC_INFERRED
                elif field.existing_calculation and "curr_to_decfloat_amount" in field.existing_calculation.lower():
                    resolved_type = "DECFLOAT34"
                    type_verif = TypeVerificationState.SOURCE_PARSED

            if resolved_type == "UNKNOWN":
                warnings.append(
                    f"ABAP data type for '{field.projected_alias}' is UNKNOWN (existence={field.field_existence_verification.value})."
                )
            for cmsg in conflicts:
                warnings.append(cmsg)

            if role == AnalyticalRole.CURRENCY_CODE or FieldSemanticClass.CURRENCY_CODE in sem_classes:
                currency_fields.append(field.projected_alias)
            if role == AnalyticalRole.UNIT_OF_MEASURE or FieldSemanticClass.UNIT_OF_MEASURE in sem_classes:
                unit_fields.append(field.projected_alias)

            entries[field.projected_alias] = SymbolTableEntry(
                field_name=field.projected_alias,
                source_entity=field.source_entity or metadata.cds_name,
                source_field=field.source_field,
                source_expression=field.source_expression,
                expression_category=field.expression_category,
                ddic_data_element=field.ddic_data_element,
                domain=field.domain,
                data_type=resolved_type,
                type_verification=type_verif,
                field_existence_verification=field.field_existence_verification,
                data_element_verification=field.data_element_verification,
                domain_verification=field.domain_verification,
                length_scale_verification=field.length_scale_verification,
                currency_semantics_verification=field.currency_semantics_verification,
                quantity_semantics_verification=field.quantity_semantics_verification,
                key_status_verification=field.key_status_verification,
                length=field.length,
                decimals=field.decimal_places,
                is_key=field.is_key,
                analytical_role=role,
                measure_subtype=det["measure_subtype"],
                semantic_classes=sem_classes,
                currency_reference=field.currency_reference,
                quantity_reference=field.quantity_unit_reference,
                text_reference=field.text_reference,
                foreign_key_association=field.foreign_key_association,
                aggregation_behavior=agg,
                source_verified=field.source_verified,
                provenance_source=field.provenance_source,
                source_lineage=field.source_lineage or f"{field.source_entity or metadata.primary_source}.{field.source_field}",
                property_sources=dict(field.property_sources),
                property_verifications=dict(field.property_verifications),
                classification_evidence=det["evidence"],
                classification_conflicts=conflicts,
                needs_review=det["needs_review"],
            )

        return FieldSymbolTable(
            sap_system_id=metadata.sap_system_id,
            primary_view=metadata.cds_name,
            entries=entries,
            parameters={p.name: p for p in metadata.parameters},
            associations={a.name: a for a in metadata.associations},
            currency_fields=currency_fields,
            unit_fields=unit_fields,
            warnings=warnings,
        )
