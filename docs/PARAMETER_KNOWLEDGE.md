# Parameter Knowledge Reference

Implemented in `backend/app/knowledge/parameters_registry.py` and enforced by `ParameterValidator`:

- **Source Parameter Forwarding:** Every mandatory parameter of the source Basic View is automatically declared on the Cube and bound in `as select from <BasicView>( ... )`.
- **Currency Conversion Parameters:** `P_DisplayCurrency : vdm_v_display_currency` and `P_ExchangeRateType : kurst` are added only when currency conversion is required by the business requirement.
- **Non-Parameterized Cubes:** When neither the Basic View nor the Cube requirement requires parameters, no `with parameters` section is generated.
- **Reporting-Specific Parameters Deferred:** `P_CurrentYear`, `P_PreviousYear`, `P_ToMonth`, and `P_AtRiskFromMonth` belong in future Consumption Views unless explicitly needed for reusable Cube logic.
