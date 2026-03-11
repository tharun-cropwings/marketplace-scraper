"""Generic MSSQL seeder with configurable table names and column mapping."""

import json
import random
from datetime import datetime, timezone, timedelta

from marketplace_scraper.seeders.base_seeder import BaseSeeder


class MssqlSeeder(BaseSeeder):
    """
    Generic MSSQL database seeder.
    Configurable table names, column mapping, and schema via YAML config.
    """

    def __init__(self, config: dict):
        super().__init__(config)
        self.conn = None
        self.cursor = None
        self.admin_id = None
        self.cat_cache = {}
        self.cond_cache = {}
        self.seller_cache = {}
        self.now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

        # Configurable table names (with defaults matching CropWings schema)
        tables = config.get("tables", {})
        self.t_users = tables.get("users", "Users")
        self.t_roles = tables.get("roles", "Roles")
        self.t_categories = tables.get("categories", "marketplace.Categories")
        self.t_conditions = tables.get("conditions", "marketplace.ProductConditions")
        self.t_products = tables.get("products", "marketplace.Products")
        self.t_listings = tables.get("listings", "marketplace.SellerListings")
        self.t_discounts = tables.get("discounts", "marketplace.SellerListingDiscounts")
        self.t_sellers = tables.get("sellers", "marketplace.Sellers")
        self.t_seller_apps = tables.get("seller_applications", "marketplace.SellerApplications")

        # Configurable commerce type categories
        self.lead_based_categories = set(config.get("lead_based_categories", [
            "Agricultural Sprayers", "Mapping & Survey Drones"
        ]))

        # Parent category mapping
        self.parent_categories = config.get("parent_categories", {
            "lead_based": "Complete Drone Systems",
            "default": "Drone Parts & Accessories",
        })

    def connect(self):
        import pymssql
        self.conn = pymssql.connect(
            server=self.db_config["server"],
            user=self.db_config["user"],
            password=self.db_config["password"],
            database=self.db_config["database"],
            port=self.db_config.get("port", 1433),
            tds_version=self.db_config.get("tds_version", "7.3"),
        )
        self.cursor = self.conn.cursor()

    def close(self):
        if self.cursor:
            self.cursor.close()
        if self.conn:
            self.conn.close()

    def seed(self, all_products: dict[str, list[dict]]):
        print("\n" + "=" * 60)
        print("  SEEDING SCRAPED PRODUCTS INTO DATABASE")
        print("=" * 60)

        self.connect()
        try:
            # Get admin user
            self.cursor.execute(
                f"SELECT TOP 1 u.Id FROM {self.t_users} u INNER JOIN {self.t_roles} r "
                f"ON u.RoleId = r.Id WHERE r.RoleName = 'Super Admin'"
            )
            row = self.cursor.fetchone()
            self.admin_id = row[0] if row else 1

            # Preload categories
            self.cursor.execute(
                f"SELECT Id, Name FROM {self.t_categories} WHERE IsDeleted = 0"
            )
            for row in self.cursor.fetchall():
                self.cat_cache[row[1]] = row[0]

            # Preload conditions
            self.cursor.execute(
                f"SELECT Id, Name FROM {self.t_conditions} WHERE IsDeleted = 0"
            )
            for row in self.cursor.fetchall():
                self.cond_cache[row[1]] = row[0]

            total_inserted = 0
            total_skipped = 0

            sites_config = self.config.get("sites", {})
            for site_name, products in all_products.items():
                print(f"\n── Seeding {site_name} ({len(products)} products) ──")
                seller_info = sites_config.get(site_name, {}).get("seller", {})
                seller_id = self._ensure_seller(site_name, seller_info)
                inserted, skipped = self._seed_products(products, seller_id)
                total_inserted += inserted
                total_skipped += skipped
                print(f"  Inserted: {inserted}, Skipped: {skipped}")

            self.conn.commit()

            print(f"\n{'=' * 60}")
            print(f"  SEED COMPLETE")
            print(f"  Total inserted: {total_inserted}")
            print(f"  Total skipped:  {total_skipped}")
            print(f"{'=' * 60}")

        except Exception as e:
            self.conn.rollback()
            print(f"\nERROR: {e}")
            import traceback
            traceback.print_exc()
            raise
        finally:
            self.close()

    def _ensure_seller(self, site_name: str, seller_info: dict) -> int:
        if site_name in self.seller_cache:
            return self.seller_cache[site_name]

        if not seller_info:
            raise ValueError(f"No seller info for {site_name}")

        phone = seller_info.get("phone", "")
        first_name = seller_info.get("firstName", seller_info.get("name", ""))
        last_name = seller_info.get("lastName", "")
        trade_name = seller_info.get("tradeName", seller_info.get("trade_name", ""))
        legal_name = seller_info.get("legalName", seller_info.get("legal_name", ""))
        gstin = seller_info.get("gstin", "")
        reg_number = seller_info.get("regNumber", seller_info.get("reg_number", ""))
        address = seller_info.get("address", {})
        if isinstance(address, dict):
            address = json.dumps(address)

        # Check existing user by phone
        self.cursor.execute(f"SELECT Id FROM {self.t_users} WHERE Phone = %s", (phone,))
        row = self.cursor.fetchone()
        if row:
            user_id = row[0]
        else:
            self.cursor.execute(f"SELECT TOP 1 Id FROM {self.t_roles} WHERE RoleName = 'Farmer'")
            role_row = self.cursor.fetchone()
            role_id = role_row[0] if role_row else 1

            self.cursor.execute(
                f"""INSERT INTO {self.t_users} (FirstName, LastName, Phone, RoleId, IsActive, IsPending,
                   StatusMessage, AddDate, UpdateDate)
                   OUTPUT INSERTED.Id VALUES (%s,%s,%s,%s,1,0,'CREATED',%s,%s)""",
                (first_name, last_name, phone, role_id, self.now, self.now),
            )
            user_id = self.cursor.fetchone()[0]

        # Check existing seller
        self.cursor.execute(f"SELECT Id FROM {self.t_sellers} WHERE UserId = %s", (user_id,))
        row = self.cursor.fetchone()
        if row:
            self.seller_cache[site_name] = row[0]
            print(f"  Seller exists: {trade_name} → Id={row[0]}")
            return row[0]

        # Create seller application
        reg_date = (datetime.now(timezone.utc) - timedelta(days=random.randint(60, 365))).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        self.cursor.execute(
            f"""INSERT INTO {self.t_seller_apps}
               (UserId, LegalCompanyName, TradeName, GSTIN, RegistrationNumber,
                RegistrationDate, OfficeAddress, BankAccountDetails, UPI,
                Status, ReviewedByUserId, ReviewedAt, RejectionReason, VersionNumber,
                IsDeleted, CreatedAt, UpdatedAt)
               OUTPUT INSERTED.Id
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s,%s)""",
            (user_id, legal_name, trade_name, gstin, reg_number,
             reg_date, address, None,
             f"{trade_name.lower().replace(' ', '')}@upi",
             1, self.admin_id, self.now, None, 1, self.now, self.now),
        )
        app_id = self.cursor.fetchone()[0]

        self.cursor.execute(
            f"""INSERT INTO {self.t_sellers}
               (UserId, SellerApplicationId, IsVerified, VerifiedAt, VerifiedByUserId,
                IsActive, IsSuspended, IsDeleted, CreatedAt)
               OUTPUT INSERTED.Id
               VALUES (%s,%s,1,%s,%s,1,0,0,%s)""",
            (user_id, app_id, self.now, self.admin_id, self.now),
        )
        seller_id = self.cursor.fetchone()[0]
        self.seller_cache[site_name] = seller_id
        print(f"  Created seller: {trade_name} → Id={seller_id}")
        return seller_id

    def _get_or_create_category(self, cat_name: str) -> int:
        if cat_name in self.cat_cache:
            return self.cat_cache[cat_name]

        is_lead = cat_name in self.lead_based_categories
        parent_name = self.parent_categories.get(
            "lead_based" if is_lead else "default",
            "Drone Parts & Accessories"
        )

        parent_id = self.cat_cache.get(parent_name)
        if not parent_id:
            self.cursor.execute(
                f"SELECT Id FROM {self.t_categories} WHERE Name = %s AND ParentCategoryId IS NULL AND IsDeleted = 0",
                (parent_name,),
            )
            row = self.cursor.fetchone()
            if row:
                parent_id = row[0]
                self.cat_cache[parent_name] = parent_id

        commerce_type = 0 if is_lead else 1

        self.cursor.execute(
            f"""INSERT INTO {self.t_categories}
               (Name, ParentCategoryId, CommerceType, IsActive, CreatedByAdminUserId, IsDeleted, CreatedAt)
               OUTPUT INSERTED.Id VALUES (%s,%s,%s,1,%s,0,%s)""",
            (cat_name, parent_id, commerce_type, self.admin_id, self.now),
        )
        cat_id = self.cursor.fetchone()[0]
        self.cat_cache[cat_name] = cat_id
        print(f"    Created category: {cat_name} → Id={cat_id}")
        return cat_id

    def _get_condition_id(self) -> int:
        if "New" in self.cond_cache:
            return self.cond_cache["New"]
        self.cursor.execute(
            f"SELECT Id FROM {self.t_conditions} WHERE Name = 'New' AND IsDeleted = 0"
        )
        row = self.cursor.fetchone()
        if row:
            self.cond_cache["New"] = row[0]
            return row[0]
        return 1

    def _seed_products(self, products: list[dict], seller_id: int) -> tuple[int, int]:
        inserted = 0
        skipped = 0

        for p in products:
            name = p.get("name", "").strip()
            if not name or len(name) < 3:
                skipped += 1
                continue

            price = p.get("price", 0)
            is_lead = p.get("lead_based", False)
            cw_cat = p.get("cw_category", self.config.get("categories", {}).get("default", "Uncategorized"))

            if cw_cat in self.lead_based_categories:
                is_lead = True

            if price <= 0 and not is_lead:
                skipped += 1
                continue

            cat_id = self._get_or_create_category(cw_cat)

            specs = {"source": p.get("source", ""), "source_url": p.get("url", "")}
            brand = p.get("brand", "")
            if brand:
                specs["brand"] = brand
            for key in ("model", "weight", "color", "features", "specifications", "sku"):
                if p.get(key):
                    specs[key] = p[key]
            if p.get("mrp"):
                specs["mrp"] = f"₹{p['mrp']:,}"

            desc = p.get("description", name)
            if not desc or len(desc) < 5:
                desc = name
            if len(desc) > 500:
                desc = desc[:497] + "..."

            media = json.dumps(p.get("images", []))
            if len(name) > 200:
                name = name[:197] + "..."

            try:
                self.cursor.execute(
                    f"""INSERT INTO {self.t_products}
                       (ProposedBySellerId, Name, Brand, CategoryId, Description, Media,
                        DynamicSpecifications, Status, ReviewedByUserId, ReviewedAt,
                        IsDeleted, CreatedAt)
                       OUTPUT INSERTED.Id
                       VALUES (%s,%s,%s,%s,%s,%s,%s,1,NULL,NULL,0,%s)""",
                    (seller_id, name, brand or "Generic", cat_id, desc, media,
                     json.dumps(specs, ensure_ascii=False), self.now),
                )
                product_id = self.cursor.fetchone()[0]
            except Exception as e:
                print(f"    WARN: Failed to insert '{name[:40]}': {e}")
                skipped += 1
                continue

            if is_lead:
                self.cursor.execute(
                    f"""INSERT INTO {self.t_listings}
                       (SellerId, ProductId, ProductConditionId, Price, Currency,
                        AvailabilityStatus, StockQuantity, ReservedQuantity,
                        ListingSpecificSpecs, IsApproved, ReviewedByUserId, ReviewedAt,
                        IsActive, IsDeleted, CreatedAt)
                       OUTPUT INSERTED.Id
                       VALUES (%s,%s,%s,%s,'INR',%s,%s,0,NULL,1,NULL,NULL,1,0,%s)""",
                    (seller_id, product_id, self._get_condition_id(),
                     price if price > 0 else 0, 0, 0, self.now),
                )
            else:
                stock = random.randint(5, 50) if p.get("in_stock", True) else 0
                avail = 0 if p.get("in_stock", True) else 1
                self.cursor.execute(
                    f"""INSERT INTO {self.t_listings}
                       (SellerId, ProductId, ProductConditionId, Price, Currency,
                        AvailabilityStatus, StockQuantity, ReservedQuantity,
                        ListingSpecificSpecs, IsApproved, ReviewedByUserId, ReviewedAt,
                        IsActive, IsDeleted, CreatedAt)
                       OUTPUT INSERTED.Id
                       VALUES (%s,%s,%s,%s,'INR',%s,%s,0,NULL,1,NULL,NULL,1,0,%s)""",
                    (seller_id, product_id, self._get_condition_id(),
                     price, avail, stock, self.now),
                )
            listing_id = self.cursor.fetchone()[0]

            discount_pct = p.get("discount_pct", 0)
            if discount_pct and discount_pct > 0 and not is_lead:
                start = datetime.now(timezone.utc) - timedelta(days=random.randint(1, 14))
                end = start + timedelta(days=random.randint(30, 90))
                self.cursor.execute(
                    f"""INSERT INTO {self.t_discounts}
                       (SellerListingId, DiscountPercentage, StartDate, EndDate,
                        IsActive, IsDeleted, CreatedAt)
                       VALUES (%s,%s,%s,%s,1,0,%s)""",
                    (listing_id, discount_pct,
                     start.strftime("%Y-%m-%dT%H:%M:%S"),
                     end.strftime("%Y-%m-%dT%H:%M:%S"), self.now),
                )

            inserted += 1

        return inserted, skipped
