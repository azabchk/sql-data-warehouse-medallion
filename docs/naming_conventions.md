# Naming Conventions

| Object | Convention | Example |
|---|---|---|
| Schemas | medallion layer names | `bronze`, `silver`, `gold` |
| Bronze tables | `<source>_<entity>` | `bronze.crm_customers`, `bronze.erp_customer_locations` |
| Silver tables | same as bronze (one cleaned table per source entity) | `silver.crm_sales` |
| Gold dimensions | `dim_<entity>` | `gold.dim_customers`, `gold.dim_products` |
| Gold facts | `fact_<process>` | `gold.fact_sales` |
| Surrogate keys | `<entity>_key` | `customer_key`, `product_key` |
| Business keys | `<entity>_id` / `<entity>_number` | `customer_id`, `product_number` |
| Audit column | `dwh_create_date` on every silver table | — |
| SQL files | numbered by execution order inside each layer folder | `01_ddl_*.sql`, `02_load_*.sql` |
| Columns | `snake_case`, singular nouns, dates end in `_date` | `order_date`, `birth_date` |
