# Writing Custom Seeders

For databases with different schemas, subclass `BaseSeeder`.

## 1. Create your seeder

```python
# my_seeders/postgres_seeder.py
from marketplace_scraper.seeders.base_seeder import BaseSeeder

class PostgresSeeder(BaseSeeder):
    def connect(self):
        import psycopg2
        self.conn = psycopg2.connect(
            host=self.db_config["server"],
            dbname=self.db_config["database"],
            user=self.db_config["user"],
            password=self.db_config["password"],
        )
        self.cursor = self.conn.cursor()

    def seed(self, all_products: dict[str, list[dict]]):
        self.connect()
        try:
            for site_name, products in all_products.items():
                for p in products:
                    self.cursor.execute(
                        "INSERT INTO products (name, price, brand, category) VALUES (%s, %s, %s, %s)",
                        (p["name"], p.get("price", 0), p.get("brand"), p.get("cw_category"))
                    )
            self.conn.commit()
        finally:
            self.close()

    def close(self):
        if self.cursor: self.cursor.close()
        if self.conn: self.conn.close()
```

## 2. Reference in config

```yaml
seeder: my_seeders.postgres_seeder.PostgresSeeder
database:
  server: localhost
  database: my_db
  user: postgres
  password: secret
```
