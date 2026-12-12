# Error Knowledge Base

Implemented in `backend/app/knowledge/errors_registry.py` and `backend/app/activation/error_handler.py`.

Includes prevention rules, diagnostic pattern matching, and minimal safe corrections (bounded to `AUTO_CORRECTION_MAX_ATTEMPTS=3`) for:
- `Function NDIV0 is unknown`
- `GET_NUMERIC_VALUE parameter type invalid`
- `Missing Semantics.quantity.unitOfMeasure`
- `Missing Semantics.amount.currencyCode`
- `Wrong data type DISPLAYCURRENCY`
- `CAST source type CUKY not supported`
- `PERCENTAGEUNIT not found`
- `CALCULATEDCURRENCYUNIT not found`
- `Calculated Unit reference only once`
- `Please use a typed literal instead of 0`
- `Then statement in measure rel. case expr. must be a valid formula or 1`
- Duplicate aliases, missing parameter bindings, unexposed associations, invalid `#SUM` on ratios/IDs, invalid Z/Y object names, CSRF 403, and ETag 412 conflicts.
