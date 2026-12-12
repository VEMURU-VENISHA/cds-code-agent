# Historical ABAP CDS Errors & Verified Prevention Patterns (Reference Only)

| Error ID | SAP Error Message | Root Cause | Prevention / Safe Correction |
|---|---|---|---|
| `ERR_NDIV0_UNKNOWN` | `Function NDIV0 is unknown` | Analytical query `NDIV0` used in CDS DDL | Defer post-aggregation ratios to Consumption or use `CASE WHEN divisor <> 0 ...` |
| `ERR_GET_NUMERIC_VALUE_PARAM` | `GET_NUMERIC_VALUE parameter type invalid` | Non-CURR/QUAN passed to `get_numeric_value()` | Validate operand type before emitting |
| `ERR_MISSING_UNIT_REF` | `Missing Semantics.quantity.unitOfMeasure` | `QUAN` projected without `@Semantics.quantity.unitOfMeasure` | Project unit field + bind annotation |
| `ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY` | `Wrong data type DISPLAYCURRENCY` | Non-existent DDIC element `DISPLAYCURRENCY` | Use `vdm_v_display_currency` or `abap.cuky` |
| `ERR_CAST_CUKY_NOT_SUPPORTED` | `CAST source type CUKY not supported` | Attempted `CAST` on `CUKY` | Block `CUKY`/`UNIT` casts in `CastValidator` |
| `ERR_PERCENTAGEUNIT_NOT_FOUND` | `PERCENTAGEUNIT not found` | Synthetic unit name referenced | Block synthetic unit references |
| `ERR_CALCULATEDCURRENCYUNIT_NOT_FOUND` | `CALCULATEDCURRENCYUNIT not found` | Synthetic currency name referenced | Block synthetic currency references |
| `ERR_CALC_UNIT_REF_ONCE` | `Calculated Unit reference only once` | Duplicate/invalid calculated unit reuse | Track calculated unit refs per field |
| `ERR_TYPED_LITERAL_ZERO` | `Please use a typed literal instead of 0` | Bare `0` in CASE/CURR branch | Use `cast( 0 as abap.dec(15,2) )` |
| `ERR_CASE_MEASURE_BRANCH` | `Then statement in measure rel. case expr. must be a valid formula or 1` | Incompatible branch type in measure CASE | Enforce uniform numeric branch types |
