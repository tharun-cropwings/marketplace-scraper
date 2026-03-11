# Adding a New Project

A "project" is a separate marketplace with its own config, sites, categories, and optional DB seeder.

## 1. Create a config file

Copy `configs/example.yaml` and customize:

```bash
cp configs/example.yaml configs/my-project.yaml
```

## 2. Configure project basics

```yaml
project: my-project
data_dir: data/my-project
```

## 3. Define categories

```yaml
categories:
  default: General
  keywords:
    - keywords: ["keyword1", "keyword2"]
      category: Category Name
```

## 4. Add sites

See [ADDING_SITES.md](ADDING_SITES.md) for details on each site type.

## 5. (Optional) Configure DB seeding

Use the built-in MSSQL seeder or write a custom one:

```yaml
seeder: marketplace_scraper.seeders.mssql_seeder.MssqlSeeder
database:
  server: your-server.database.windows.net
  database: your-db
  user: your-user
  password: your-password
```

For custom DB schemas, see [CUSTOM_SEEDERS.md](CUSTOM_SEEDERS.md).

## 6. Run

```bash
python -m marketplace_scraper --config configs/my-project.yaml --scrape-only
```
