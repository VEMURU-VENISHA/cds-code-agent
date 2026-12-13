# Remaining Issues & Verification Boundaries

1. **Gemini Free-Tier Daily Quota (`RPD=20`):** Remaining live Gemini runs (`ZDCL` resume for Sales 2023 + Sales 2025 & other scenarios) are `PENDING_QUOTA_RESET`.
2. **SAP S3D Syntax Check & Activation:** Corporate S3D network unavailable from home (`SAP_LIVE_READ_ONLY=true`). All generated artifacts are offline-validated only, NOT SAP-activated.
3. **DCL `inheriting conditions` Target Entity:** When `ZI_SALES_COMP` has no DCL of its own, `grant select on <Cube> where inheriting conditions from entity;` should explicitly target a DCL-enabled entity or PFCG auth rule before S3D activation.
