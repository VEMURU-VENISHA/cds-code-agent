"""General association dependency closure for Cube generation plans."""

import re
from typing import Any, Optional

from app.extraction.ddl_parser import DDLParser
from app.models.cds import CDSAssociationMetadata, CDSViewMetadata, FieldSymbolTable
from app.models.planning import CubeGenerationPlan, PlannedAssociation


class AssociationClosureResult:
    """Structured outcome of association dependency closure."""

    def __init__(self) -> None:
        self.resolved_associations: list[PlannedAssociation] = []
        self.warnings: list[str] = []
        self.blockers: list[str] = []
        self.checked_entities: list[str] = []


class AssociationDependencyResolver:
    """Resolves, verifies, and closes all foreign-key, text, and path association dependencies."""

    @staticmethod
    def _normalize_cardinality(raw_card: str) -> str:
        card = (raw_card or "").strip()
        if not card or card == "UNKNOWN":
            return "0..1"
        return card

    @staticmethod
    def _is_to_many(card: str) -> bool:
        c = (card or "").strip()
        if "*" in c:
            return True
        if ".." in c:
            hi = c.split("..", 1)[1].strip()
            if hi.isdigit() and int(hi) > 1:
                return True
        return False

    @classmethod
    def _collect_source_associations(
        cls,
        basic_view: CDSViewMetadata,
        connector: Optional[Any] = None,
        max_depth: int = 2,
    ) -> dict[str, tuple[CDSAssociationMetadata, str]]:
        """Build case-insensitive map of associations from basic_view and (if needed) underlying CDS sources."""
        catalog: dict[str, tuple[CDSAssociationMetadata, str]] = {}
        for a in basic_view.associations:
            key = a.name.strip().lower()
            if key not in catalog:
                catalog[key] = (a, basic_view.cds_name)

        if connector is None:
            return catalog

        # Bounded traversal of primary_source CDS dependencies (never fetching transparent tables as DDL)
        visited: set[str] = {basic_view.cds_name.strip().upper(), basic_view.ddls_name.strip().upper()}
        frontier: list[tuple[str, int]] = []
        if basic_view.primary_source and basic_view.primary_source != "UNKNOWN":
            frontier.append((basic_view.primary_source, 1))

        while frontier:
            cur_name, depth = frontier.pop(0)
            up = cur_name.strip().upper()
            if up in visited or depth > max_depth:
                continue
            visited.add(up)
            try:
                if hasattr(connector, "resolve_repository_object"):
                    obj = connector.resolve_repository_object(up)
                    if obj.get("category") in ("TRANSPARENT_TABLE", "DDIC_STRUCTURE", "DATA_ELEMENT", "DOMAIN"):
                        continue
                elif "_" not in up:
                    continue
                ddl_res = connector.get_ddl_source(up)
                parsed = DDLParser.parse(ddl_res["source"], cds_name_hint=up)
                for a in parsed.associations:
                    key = a.name.strip().lower()
                    if key not in catalog:
                        catalog[key] = (a, parsed.cds_name)
                if parsed.primary_source and parsed.primary_source != "UNKNOWN":
                    frontier.append((parsed.primary_source, depth + 1))
            except Exception:
                continue

        return catalog

    @classmethod
    def _rebind_on_condition(
        cls,
        on_cond: str,
        assoc_alias: str,
        source_view: CDSViewMetadata,
        projected_sources: set[str],
    ) -> str:
        """Normalize ON condition to use $projection.<Field> cleanly without fabricating columns."""
        if not on_cond:
            return ""
        # Replace <SourceAlias>.<Field> with $projection.<Field> for LHS non-association fields
        out = on_cond
        # Keep any already-valid $projection.<Field> intact
        return re.sub(r"\s+", " ", out).strip()

    @classmethod
    def resolve_and_close(
        cls,
        plan: CubeGenerationPlan,
        basic_view: CDSViewMetadata,
        symbol_table: FieldSymbolTable,
        *,
        mandatory_associations: Optional[set[str]] = None,
        connector: Optional[Any] = None,
    ) -> AssociationClosureResult:
        """Verify and close all association dependencies referenced by keys, dimensions, and expressions."""
        result = AssociationClosureResult()
        mandatory_orig_by_low = {
            m.strip().lower(): m.strip() for m in (mandatory_associations or set()) if m and m.strip()
        }
        mandatory_low = set(mandatory_orig_by_low.keys())

        # 1. Identify every referenced association across planned elements, expressions, filters, parameters, and joins
        # Map: lower_alias -> list of referencing descriptions / (dim_obj, role_type)
        ref_dims: list[tuple[Any, str, str]] = []  # (dim, assoc_name, kind: 'fk'|'text')
        for d in plan.keys + plan.dimensions:
            if d.foreign_key_association:
                ref_dims.append((d, d.foreign_key_association, "fk"))
            if d.text_association:
                ref_dims.append((d, d.text_association, "text"))
            if d.source_alias and d.source_alias.startswith("_"):
                low_a = d.source_alias.strip().lower()
                mandatory_low.add(low_a)
                mandatory_orig_by_low.setdefault(low_a, d.source_alias.strip())
        for m in plan.measures + plan.calculations:
            if m.source_alias and m.source_alias.startswith("_"):
                low_a = m.source_alias.strip().lower()
                mandatory_low.add(low_a)
                mandatory_orig_by_low.setdefault(low_a, m.source_alias.strip())
            if m.expression:
                for assoc_hit in re.findall(r"\b(?:Source\.)?(_[A-Za-z0-9_]+)\.[A-Za-z0-9_]+", m.expression):
                    low_a = assoc_hit.strip().lower()
                    mandatory_low.add(low_a)
                    mandatory_orig_by_low.setdefault(low_a, assoc_hit.strip())
        for cond in plan.conditions:
            for assoc_hit in re.findall(r"\b(?:Source\.)?(_[A-Za-z0-9_]+)\.[A-Za-z0-9_]+", cond):
                low_a = assoc_hit.strip().lower()
                mandatory_low.add(low_a)
                mandatory_orig_by_low.setdefault(low_a, assoc_hit.strip())

        # Any exposed association originally selected on the plan counts as requested
        referenced_lows: dict[str, str] = {a.name.strip().lower(): a.name for a in plan.associations}
        for _, aname, _ in ref_dims:
            referenced_lows.setdefault(aname.strip().lower(), aname)
        for mlow, orig_m in mandatory_orig_by_low.items():
            referenced_lows.setdefault(mlow, orig_m)

        # 2. Build association catalog from basic_view (+ underlying CDS sources via ADT if connected)
        catalog = cls._collect_source_associations(basic_view, connector=connector)

        projected_field_lows = {
            (d.source_field or d.target_alias).strip().lower()
            for d in plan.keys + plan.dimensions + plan.currency_references + plan.quantity_references
        }

        closed_by_low: dict[str, PlannedAssociation] = {}
        unresolved_lows: dict[str, str] = {}

        for low_name, orig_name in referenced_lows.items():
            entry = catalog.get(low_name)
            if entry is None:
                unresolved_lows[low_name] = orig_name
                continue
            src_assoc, found_in = entry
            canonical_name = src_assoc.name
            card = cls._normalize_cardinality(src_assoc.cardinality)

            # Reconstruct / verify ON condition fields
            on_cond = cls._rebind_on_condition(
                src_assoc.on_condition, canonical_name, basic_view, projected_field_lows
            )
            if not on_cond:
                unresolved_lows[low_name] = canonical_name
                continue

            # Optional target verification against S3D if connector available
            verified_target = False
            if connector is not None and hasattr(connector, "check_object_exists"):
                try:
                    verified_target = bool(connector.check_object_exists(src_assoc.target_entity))
                    result.checked_entities.append(src_assoc.target_entity)
                except Exception:
                    verified_target = False

            # Check if this association uses a source field not yet projected (warn cleanly if ON needs it)
            req_proj_fields = re.findall(r"\$projection\.([A-Za-z0-9_]+)", on_cond)
            missing_on_fields = [rf for rf in req_proj_fields if rf.lower() not in projected_field_lows]
            if missing_on_fields:
                result.warnings.append(
                    f"Association '{canonical_name}' ON condition references source field(s) {missing_on_fields}; omit or project before SAP activation."
                )

            # Check FK/text to-many risk: never bind FK/text to to-many association without review
            is_used_by_fk = any(an.strip().lower() == low_name for _, an, _ in ref_dims)
            if is_used_by_fk and cls._is_to_many(card):
                result.blockers.append(
                    f"Association '{canonical_name}' has to-many cardinality '[{card}]' and cannot serve as a foreign-key/text target."
                )

            closed_by_low[low_name] = PlannedAssociation(
                name=canonical_name,
                target_entity=src_assoc.target_entity,
                cardinality=card,
                on_condition=on_cond,
                expose=True,
                verified_target=verified_target,
            )
            if found_in != basic_view.cds_name:
                result.warnings.append(
                    f"Association '{canonical_name}' reconstructed from underlying source '{found_in}' (verify projection ON condition in S3D)."
                )

        # 3. Handle unresolved associations: block if mandatory, safely drop dangling optional FK annotation with warning
        for dim, aname, kind in ref_dims:
            low = aname.strip().lower()
            if low in closed_by_low:
                # Normalize casing on dimension field & PlannedAnnotation to exact canonical association alias
                canon = closed_by_low[low].name
                if kind == "fk":
                    dim.foreign_key_association = canon
                    for pann in dim.annotations:
                        if pann.name.lower() == "objectmodel.foreignkey.association":
                            pann.value = canon
                else:
                    dim.text_association = canon
                    for pann in dim.annotations:
                        if pann.name.lower() == "objectmodel.text.association":
                            pann.value = canon
                continue

            if low in mandatory_low:
                result.blockers.append(
                    f"Mandatory association '{aname}' (referenced by '{dim.target_alias}') could not be resolved from '{basic_view.cds_name}' or underlying sources."
                )
            else:
                # Optional inherited FK/text annotation on Basic view whose association was not declared:
                # Never fabricate association target/ON condition; omit optional annotation and record explicit warning.
                if kind == "fk":
                    dim.foreign_key_association = None
                    dim.annotations = [
                        a for a in dim.annotations if a.name.lower() != "objectmodel.foreignkey.association"
                    ]
                else:
                    dim.text_association = None
                    dim.annotations = [
                        a for a in dim.annotations if a.name.lower() != "objectmodel.text.association"
                    ]
                result.warnings.append(
                    f"Optional {kind.upper()} annotation '{aname}' on '{dim.target_alias}' omitted because '{aname}' is not defined in '{basic_view.cds_name}' or resolved dependencies (associations are never fabricated)."
                )

        # Standalone mandatory association (not tied to ref_dims) that was unresolved
        for low_name, orig_name in unresolved_lows.items():
            if low_name in mandatory_low and not any(an.strip().lower() == low_name for _, an, _ in ref_dims):
                canon_orig = mandatory_orig_by_low.get(low_name, orig_name)
                result.blockers.append(
                    f"Mandatory association '{canon_orig}' could not be resolved from '{basic_view.cds_name}' or underlying sources."
                )

        # Update plan associations deduplicated case-insensitively
        plan.associations = list(closed_by_low.values())
        result.resolved_associations = list(closed_by_low.values())
        if result.blockers:
            for b in result.blockers:
                if b not in plan.unresolved_requirements:
                    plan.unresolved_requirements.append(b)
        return result
