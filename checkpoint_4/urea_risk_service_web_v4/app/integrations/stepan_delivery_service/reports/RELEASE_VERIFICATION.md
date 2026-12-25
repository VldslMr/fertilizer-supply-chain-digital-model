# Проверка сборки для GitHub

- Main inspected: 5a3943bb12b890def49c3295c24aeac9b250fc29 (PR #2).
- 2 release unittest groups passed (all 66 scenarios, crosswalk, FastAPI selectors and errors, route namespace, example).
- 16 baseline calculation/API tests passed on local test environment.
- Compared original v5 with the release over 66 route/scenario combinations × 3 cargo sizes (10 000, 40 000, 69 285 t): exact equality of distance, time, price, price basis, both cost components and statistical estimate.
- SQLite integrity_check=ok, foreign_key_check empty; missing route ranks preserved as NULL (10 rows = 5 candidate pairs × 2 variants).
- Snapshot 33 rows: 19 monthly ML, 11 annual estimates, 3 physical only. Rate/coverage fields equal original.
- Commercial benchmark fields are intentionally withheld in public candidate. Historical validation aggregate metrics retained.
- No new ML fit was executed for this packaging step; metrics are from the prior verified v5 experiments. Shared FastAPI app is not present in the inspected repository; no live deployment was tested. Server import paths and HTTP routes were tested in the release demo, not in an already deployed team service.
