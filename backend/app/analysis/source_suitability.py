"""Business-domain-aware, dependency-traversing Basic CDS View suitability & discovery."""

import re
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.connectors.adt_connector import SAPADTConnector
from app.extraction.ddl_parser import DDLParser
from app.models.cds import CDSViewMetadata, FieldSymbolTable
from app.models.common import AnalyticalRole, CheckStatus, FieldSemanticClass, TypeVerificationState


class SourceSuitabilityReport(BaseModel):
    """Separated technical, domain, grain, and analytical compatibility assessment."""

    cds_name: str
    ddls_name: str
    vdm_type: str
    analytical_category: str
    entity_type: str
    classification: str  # SUITABLE_BASIC_TRANSACTIONAL | SUITABLE_WITH_REVIEW | UNSUITABLE_DIMENSION_OR_TEXT | UNSUITABLE_EXISTING_CUBE | UNSUITABLE_CONSUMPTION | UNSUITABLE_NO_MEASURES
    status: CheckStatus
    suitable_for_cube_generation: bool
    business_domain: str = "General"
    domain_compatibility: str = "NOT_EVALUATED"  # COMPATIBLE | RELATED_SD | DOMAIN_MISMATCH | NOT_EVALUATED
    transactional_grain_suitability: str = "PASS"  # PASS | REVIEW | FAIL
    analytical_usage_compatibility: str = "COMPATIBLE"  # COMPATIBLE | DIMENSION_MASTER_DATA | EXISTING_CUBE | CONSUMPTION_ONLY | REVIEW_REQUIRED
    reuse_classification: str = "UNVERIFIED_REUSE"  # RELEASED_STANDARD | UNVERIFIED_REUSE | PRIVATE_INTERNAL_REVIEW
    api_release_state: str = "UNKNOWN"
    supported_capabilities: list[str] = Field(default_factory=list)
    modeling_pattern: str = "UNKNOWN"
    overall_recommendation: str = "RECOMMENDED"  # RECOMMENDED | SUITABLE_ALTERNATIVE | REVIEW_REQUIRED | REVIEW_REQUIRED_PRIVATE_SOURCE | DOMAIN_MISMATCH | UNSUITABLE
    suitability_stage: str = "STAGE_A_STRUCTURAL"  # STAGE_A_STRUCTURAL | STAGE_B_REQUIREMENT_AWARE
    stage_b_status: str = "SUITABLE"  # SUITABLE | SUITABLE_WITH_WARNINGS | ARCHITECT_REVIEW_REQUIRED | ALTERNATIVE_SOURCE_AVAILABLE | UNSUITABLE
    override_applied: bool = False
    override_justification: Optional[str] = None
    key_count: int = 0
    transactional_measure_count: int = 0
    monetary_measure_count: int = 0
    quantity_measure_count: int = 0
    date_field_count: int = 0
    currency_ref_count: int = 0
    unit_ref_count: int = 0
    association_count: int = 0
    sap_verified_type_count: int = 0
    unknown_type_count: int = 0
    covered_requirement_fields: list[str] = Field(default_factory=list)
    missing_requirement_fields: list[str] = Field(default_factory=list)
    requirement_coverage_ratio: float = 0.0
    analytical_anomalies: list[str] = Field(default_factory=list)
    underlying_dependencies_checked: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SourceSuitabilityAnalyzer:
    """Evaluates technical, domain, grain, and analytical suitability of a CDS view."""

    DOMAIN_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("Procurement", ("vdmmmpur", "purchase", "purchasing", "ekko", "ekpo", "supplier", "poitem")),
        ("Billing", ("vdmsdbil", "billing", "vbrk", "vbrp", "invoice")),
        ("Sales", ("vdmsdsls", "sales", "vbak", "vbap", "salesdoc", "salesorder")),
        ("Inventory", ("vdmmmim", "inventory", "materialstock", "materialdocument", "matdoc", "mseg")),
        ("Finance", ("vdmfi", "journalentry", "acdoca", "bkpf", "bseg", "glaccount", "accounting")),
        ("Controlling", ("vdmco", "costcenter", "profitcenter", "coep")),
        ("Manufacturing", ("vdmpp", "manufacturing", "productionorder", "afko", "afpo")),
        ("Logistics", ("vdmle", "delivery", "likp", "lips", "shipment")),
    )

    @classmethod
    def detect_source_domain(cls, view: CDSViewMetadata) -> str:
        """Infer SAP application domain from package, CDS name, DDLS name, and primary source."""
        haystack = re.sub(
            r"[^a-z0-9]",
            "",
            f"{view.package} {view.ddls_name} {view.cds_name} {view.primary_source}".lower(),
        )
        for domain, cues in cls.DOMAIN_PATTERNS:
            if any(c in haystack for c in cues):
                return domain
        return "General"

    @staticmethod
    def evaluate_domain_compatibility(source_domain: str, target_domain: str) -> str:
        if not target_domain or target_domain == "General":
            return "NOT_EVALUATED"
        norm_map = {"purchasing": "procurement", "mm-pur": "procurement"}
        s_dom = norm_map.get(source_domain.strip().lower(), source_domain.strip().lower())
        t_dom = norm_map.get(target_domain.strip().lower(), target_domain.strip().lower())
        if s_dom == t_dom:
            return "COMPATIBLE"
        if {s_dom, t_dom} <= {"sales", "billing"}:
            return "RELATED_SD"
        if s_dom == "general":
            return "UNKNOWN"
        return "DOMAIN_MISMATCH"

    @classmethod
    def evaluate_requirement_coverage(
        cls,
        symbol_table: FieldSymbolTable,
        required_terms: Optional[list[str]],
    ) -> tuple[list[str], list[str], float]:
        if not required_terms:
            return [], [], 1.0
        norm_entries = {re.sub(r"[^a-z0-9]", "", k.lower()): k for k in symbol_table.entries}
        synonyms = {
            "customer": ("customer", "soldtoparty"),
            "soldtoparty": ("soldtoparty", "customer"),
            "material": ("material", "product"),
            "product": ("product", "material"),
            "supplier": ("supplier", "vendor"),
            "netsalesamount": ("netamount", "netsalesamount", "netvalue"),
            "purchaseordernetamount": ("netamount", "purchaseordernetamount"),
            "billingdate": ("billingdocumentdate", "billingdate", "creationdate"),
            "billingquantity": ("billingquantity", "requestedquantity", "orderquantity"),
        }
        covered: list[str] = []
        missing: list[str] = []
        for term in required_terms:
            norm = re.sub(r"[^a-z0-9]", "", term.lower())
            if norm in norm_entries or any(s in norm_entries for s in synonyms.get(norm, ())):
                covered.append(term)
            elif len(norm) >= 4 and any(norm in ek for ek in norm_entries):
                covered.append(term)
            else:
                missing.append(term)
        ratio = round(len(covered) / max(1, len(required_terms)), 3)
        return covered, missing, ratio

    @classmethod
    def evaluate(
        cls,
        view: CDSViewMetadata,
        symbol_table: FieldSymbolTable,
        allow_reviewed_override: bool = False,
        override_justification: Optional[str] = None,
        target_domain: Optional[str] = None,
        required_terms: Optional[list[str]] = None,
    ) -> SourceSuitabilityReport:
        vdm = (view.vdm_type or "UNKNOWN").upper()
        cat = (view.analytical_category or "UNKNOWN").upper()
        src_domain = cls.detect_source_domain(view)
        dom_compat = cls.evaluate_domain_compatibility(src_domain, target_domain or "")

        key_count = sum(1 for e in symbol_table.entries.values() if e.is_key)
        monetary_count = sum(
            1
            for e in symbol_table.entries.values()
            if FieldSemanticClass.MONETARY_AMOUNT in e.semantic_classes and e.analytical_role == AnalyticalRole.MEASURE
        )
        quantity_count = sum(
            1
            for e in symbol_table.entries.values()
            if FieldSemanticClass.QUANTITY in e.semantic_classes and e.analytical_role == AnalyticalRole.MEASURE
        )
        measure_count = monetary_count + quantity_count
        date_count = sum(
            1 for e in symbol_table.entries.values() if FieldSemanticClass.DATE in e.semantic_classes
        )
        sap_verified = sum(
            1 for e in symbol_table.entries.values() if e.type_verification == TypeVerificationState.SAP_VERIFIED
        )
        unknown_types = sum(
            1 for e in symbol_table.entries.values() if e.data_type == "UNKNOWN"
        )

        covered, missing, cov_ratio = cls.evaluate_requirement_coverage(symbol_table, required_terms)

        reasons: list[str] = []
        warnings: list[str] = []
        anomalies: list[str] = []

        grain_ok = "PASS" if key_count >= 1 else "FAIL"
        analytical_compat = "COMPATIBLE"

        # Technical suitability evaluation (never infer from naming prefix alone)
        if vdm == "#CONSUMPTION":
            classification = "UNSUITABLE_CONSUMPTION"
            suitable = False
            status = CheckStatus.FAIL
            analytical_compat = "CONSUMPTION_ONLY"
            reasons.append("Source view is annotated @VDM.viewType: #CONSUMPTION; Cubes must be built from Basic/Composite sources.")
        elif cat == "#CUBE":
            classification = "UNSUITABLE_EXISTING_CUBE"
            suitable = False
            status = CheckStatus.FAIL
            analytical_compat = "EXISTING_CUBE"
            reasons.append("Source view is already an analytical #CUBE; select the underlying Basic View instead.")
        elif cat in ("#DIMENSION", "#TEXT"):
            if cat == "#DIMENSION" and measure_count > 0:
                classification = "SUITABLE_WITH_REVIEW"
                suitable = True
                status = CheckStatus.WARNING
                analytical_compat = "REVIEW_REQUIRED"
                anomalies.append(
                    f"Analytical anomaly: '{view.cds_name}' is annotated {cat} yet exposes {measure_count} transactional measure(s); requires architect review or item-level alternative."
                )
                warnings.append(
                    f"Source '{view.cds_name}' has @Analytics.dataCategory: #DIMENSION with {measure_count} measure(s); verify grain against requirement."
                )
            else:
                classification = "UNSUITABLE_DIMENSION_OR_TEXT"
                suitable = False
                status = CheckStatus.FAIL
                analytical_compat = "DIMENSION_MASTER_DATA"
                reasons.append(
                    f"Source view '{view.cds_name}' has @Analytics.dataCategory: {cat} "
                    f"(VDM.viewType={vdm}, measures={measure_count}). Dimension/Text views are master-data targets, not transactional Cube fact sources."
                )
        elif vdm == "#BASIC" and measure_count > 0:
            classification = "SUITABLE_BASIC_TRANSACTIONAL"
            suitable = True
            status = CheckStatus.PASS
            reasons.append(
                f"Verified @VDM.viewType: #BASIC with {measure_count} transactional measure(s) and {key_count} key(s)."
            )
        elif vdm == "#BASIC" and measure_count == 0:
            classification = "UNSUITABLE_NO_MEASURES"
            suitable = False
            status = CheckStatus.WARNING
            analytical_compat = "REVIEW_REQUIRED"
            reasons.append(
                f"Source view '{view.cds_name}' is #BASIC but contains 0 monetary/quantity measures."
            )
        else:
            classification = "SUITABLE_WITH_REVIEW"
            suitable = measure_count > 0
            status = CheckStatus.WARNING if suitable else CheckStatus.FAIL
            analytical_compat = "REVIEW_REQUIRED"
            warnings.append(
                f"Source @VDM.viewType is '{vdm}' (expected #BASIC); transactional measures detected={measure_count}."
            )

        if dom_compat == "DOMAIN_MISMATCH":
            suitable = False
            status = CheckStatus.FAIL
            reasons.append(
                f"Business-domain mismatch: '{view.cds_name}' belongs to '{src_domain}' (package={view.package}), incompatible with requested domain '{target_domain}'."
            )

        if not suitable and dom_compat != "DOMAIN_MISMATCH" and allow_reviewed_override and (override_justification or "").strip():
            suitable = True
            status = CheckStatus.WARNING
            warnings.append(
                f"Architect override applied for '{classification}': {override_justification}"
            )

        if unknown_types > 0:
            warnings.append(
                f"{unknown_types} field(s) still have UNKNOWN DDIC data types (SAP_VERIFIED={sap_verified})."
            )

        # Evaluate API reuse / private VDM posture (do not blindly assume P_ is unsuitable or safe)
        is_private = (
            view.is_private_vdm
            or view.ddls_name.upper().startswith("P_")
            or view.cds_name.upper().startswith("P_")
            or "XPRA" in (view.package or "").upper()
        )
        api_rel = (view.api_release_state or "UNKNOWN").upper()
        if is_private:
            reuse_cls = "PRIVATE_INTERNAL_REVIEW"
            if suitable:
                status = CheckStatus.WARNING
            warnings.append(
                f"Source '{view.cds_name}' (package={view.package}) carries private/internal cues (P_/@VDM.private/internal package); API release='{api_rel}'. Requires architectural reuse review before production."
            )
        elif "RELEASED" in api_rel or "C1" in api_rel or "C2" in api_rel:
            reuse_cls = "RELEASED_STANDARD"
        else:
            reuse_cls = "UNVERIFIED_REUSE"

        if dom_compat == "DOMAIN_MISMATCH":
            overall_rec = "DOMAIN_MISMATCH"
        elif suitable and is_private:
            overall_rec = "REVIEW_REQUIRED_PRIVATE_SOURCE"
        elif suitable and status == CheckStatus.PASS:
            overall_rec = "RECOMMENDED"
        elif suitable:
            overall_rec = "REVIEW_REQUIRED"
        elif cat in ("#DIMENSION", "#TEXT") and measure_count > 0:
            overall_rec = "REVIEW_REQUIRED"
        else:
            overall_rec = "UNSUITABLE"

        return SourceSuitabilityReport(
            cds_name=view.cds_name,
            ddls_name=view.ddls_name,
            vdm_type=vdm,
            analytical_category=cat,
            entity_type=view.entity_type.value,
            classification=classification,
            status=status,
            suitable_for_cube_generation=suitable,
            business_domain=src_domain,
            domain_compatibility=dom_compat,
            transactional_grain_suitability=grain_ok,
            analytical_usage_compatibility=analytical_compat,
            reuse_classification=reuse_cls,
            api_release_state=view.api_release_state,
            supported_capabilities=view.supported_capabilities,
            modeling_pattern=view.modeling_pattern,
            overall_recommendation=overall_rec,
            override_applied=bool(dom_compat != "DOMAIN_MISMATCH" and allow_reviewed_override and (override_justification or "").strip()),
            override_justification=override_justification,
            key_count=key_count,
            transactional_measure_count=measure_count,
            monetary_measure_count=monetary_count,
            quantity_measure_count=quantity_count,
            date_field_count=date_count,
            currency_ref_count=len(symbol_table.currency_fields),
            unit_ref_count=len(symbol_table.unit_fields),
            association_count=len(view.associations),
            sap_verified_type_count=sap_verified,
            unknown_type_count=unknown_types,
            covered_requirement_fields=covered,
            missing_requirement_fields=missing,
            requirement_coverage_ratio=cov_ratio,
            analytical_anomalies=anomalies,
            reasons=reasons,
            warnings=warnings,
        )


class CandidateBasicViewFinder:
    """Requirement-aware, dependency-traversing Basic CDS candidate discovery against live S3D."""

    DEFAULT_PATTERNS = (
        "I_SALESDOCUMENTITEM",
        "I_SALESDOCUMENT",
        "I_BILLINGDOCUMENTITEM",
        "I_PURCHASEORDERITEM",
        "I_PURCHASINGDOCUMENTITEM",
    )

    DOMAIN_SEARCH_PATTERNS: dict[str, tuple[str, ...]] = {
        "Sales": (
            "I_SALESDOCUMENTITEM",
            "I_SALESDOCUMENT",
            "I_SALESDOCUMENTBASIC",
            "I_SALESORDERITEM",
            "I_BILLINGDOCUMENTITEM",
            "I_BILLINGDOCUMENTITEMBASIC",
        ),
        "Billing": (
            "I_BILLINGDOCUMENTITEM",
            "I_BILLINGDOCUMENTITEMBASIC",
            "I_BILLINGDOCUMENT",
            "I_SALESDOCUMENTITEM",
        ),
        "Procurement": (
            "I_PURCHASEORDERITEM",
            "R_PURCHASINGDOCUMENTITEM",
            "I_PURCHASINGDOCUMENTITEM",
            "I_PURCHASEORDER",
        ),
        "Inventory": (
            "I_MATERIALSTOCK",
            "I_MATERIALDOCUMENTITEM",
            "I_MATLDOCUMENTITEM",
        ),
        "Finance": (
            "I_JOURNALENTRYITEM",
            "I_OPERATIONALACCTGDOCITEM",
        ),
    }

    @staticmethod
    def _looks_like_cds_dependency(name: str) -> bool:
        up = (name or "").strip().upper()
        if not up or up == "UNKNOWN":
            return False
        # SAP VDM/custom CDS names usually contain '_' (e.g. I_SALESDOCUMENTBASIC, R_PURCHASINGDOCUMENTITEM)
        return "_" in up or up.startswith(("I_", "R_", "C_", "P_", "Z_", "Y_"))

    @classmethod
    def find_candidates(
        cls,
        connector: SAPADTConnector,
        query_patterns: Optional[list[str]] = None,
        limit: int = 8,
        target_domain: Optional[str] = None,
        required_terms: Optional[list[str]] = None,
        max_dependency_depth: int = 1,
    ) -> list[dict[str, Any]]:
        """Search S3D, inspect DDL + underlying CDS dependencies, and rank by domain, suitability, and coverage."""
        if query_patterns:
            patterns = list(query_patterns)
        elif target_domain and target_domain in cls.DOMAIN_SEARCH_PATTERNS:
            patterns = list(cls.DOMAIN_SEARCH_PATTERNS[target_domain])
        else:
            patterns = list(cls.DEFAULT_PATTERNS)

        seen: set[str] = set()
        candidates: list[dict[str, Any]] = []
        from app.analysis.field_classifier import FieldClassifier

        def inspect_view(ddls_candidate: str, object_uri: Optional[str], depth: int, parent_name: Optional[str] = None) -> None:
            up_name = ddls_candidate.strip().upper()
            if not up_name or up_name in seen or up_name.endswith("TEXT") or len(candidates) >= limit:
                return
            seen.add(up_name)
            try:
                meta = connector.get_cds_metadata(up_name, object_uri=object_uri)
                ddl = connector.get_ddl_source(meta["ddls_name"], source_uri=meta.get("source_uri"))
                parsed = DDLParser.parse(ddl["source"], cds_name_hint=meta["ddls_name"])
                parsed.package = meta.get("package", "UNKNOWN")
                parsed.activation_status = meta.get("activation_status", "UNKNOWN")

                sym = FieldClassifier.build_symbol_table(parsed)
                suit = SourceSuitabilityAnalyzer.evaluate(
                    parsed,
                    sym,
                    target_domain=target_domain,
                    required_terms=required_terms,
                )

                # Dependency-aware inspection when a candidate is unsuitable or references a Basic CDS source
                deps_checked: list[str] = []
                if depth < max_dependency_depth:
                    dep_targets: list[str] = []
                    if cls._looks_like_cds_dependency(parsed.primary_source):
                        dep_targets.append(parsed.primary_source)
                    for sd in parsed.source_dependencies[:2]:
                        if cls._looks_like_cds_dependency(sd) and sd not in dep_targets:
                            dep_targets.append(sd)
                    for dep_name in dep_targets:
                        if dep_name.upper() not in seen and len(candidates) < limit:
                            deps_checked.append(dep_name)

                reason = "; ".join(suit.reasons) if suit.reasons else "; ".join(suit.warnings)
                if suit.analytical_anomalies:
                    reason = f"{reason} | {suit.analytical_anomalies[0]}"

                candidates.append(
                    {
                        "ddls_name": meta["ddls_name"],
                        "cds_name": parsed.cds_name,
                        "package": parsed.package,
                        "primary_source": parsed.primary_source,
                        "discovered_via_parent": parent_name,
                        "underlying_cds_dependencies": [d for d in parsed.source_dependencies if cls._looks_like_cds_dependency(d)],
                        "business_domain": suit.business_domain,
                        "domain_compatibility": suit.domain_compatibility,
                        "vdm_type": suit.vdm_type,
                        "analytical_category": suit.analytical_category,
                        "classification": suit.classification,
                        "reuse_classification": suit.reuse_classification,
                        "overall_recommendation": suit.overall_recommendation,
                        "suitable": suit.suitable_for_cube_generation,
                        "key_count": suit.key_count,
                        "transactional_measure_count": suit.transactional_measure_count,
                        "monetary_measure_count": suit.monetary_measure_count,
                        "quantity_measure_count": suit.quantity_measure_count,
                        "currency_ref_count": suit.currency_ref_count,
                        "unit_ref_count": suit.unit_ref_count,
                        "date_field_count": suit.date_field_count,
                        "association_count": suit.association_count,
                        "field_count": len(parsed.fields),
                        "requirement_coverage_ratio": suit.requirement_coverage_ratio,
                        "covered_requirement_fields": suit.covered_requirement_fields,
                        "missing_requirement_fields": suit.missing_requirement_fields,
                        "analytical_anomalies": suit.analytical_anomalies,
                        "selection_or_rejection_reason": reason or suit.classification,
                    }
                )

                for dep_name in deps_checked:
                    inspect_view(dep_name, None, depth + 1, parent_name=meta["ddls_name"])
            except Exception:
                return

        for pat in patterns:
            if len(candidates) >= limit:
                break
            try:
                hits = connector.search_cds(pat, max_results=4)
            except Exception:
                hits = []
            if not hits and "_" in pat and "*" not in pat:
                hits = [{"name": pat, "uri": None}]
            for hit in hits:
                if len(candidates) >= limit:
                    break
                inspect_view(hit.get("name", ""), hit.get("uri"), depth=0)

        def _rank_key(c: dict[str, Any]) -> tuple[int, int, int, float, int]:
            dom_score = {"COMPATIBLE": 3, "RELATED_SD": 2, "NOT_EVALUATED": 1, "UNKNOWN": 1, "DOMAIN_MISMATCH": 0}.get(
                str(c.get("domain_compatibility")), 1
            )
            suit_score = 2 if c.get("suitable") else (1 if c.get("analytical_anomalies") else 0)
            reuse_score = 0 if c.get("reuse_classification") == "PRIVATE_INTERNAL_REVIEW" else 1
            cov_score = float(c.get("requirement_coverage_ratio") or 0.0)
            meas_score = int(c.get("transactional_measure_count") or 0)
            return (dom_score, suit_score, reuse_score, cov_score, meas_score)

        candidates.sort(key=_rank_key, reverse=True)
        return candidates
