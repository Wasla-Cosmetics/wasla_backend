# Historical Wasla Planning Document (Superseded)

> This proposed MVP handoff is retained for decision history only. It is not a
> description of the current repository and is not the implementation source of
> truth. The running code, migrations, tests, `README.md`, and focused feature
> documentation under `docs/features/` define the currently implemented Wasla
> marketplace behavior. Proposed sellers, offers, commissions, payments,
> shipments, returns, refunds, disputes, notifications, and other future modules
> in this file are not implemented merely because they are described below.

# Wasla — MVP Product Requirements & Team Handoff

| Field | Value |
|---|---|
| Document ID | WASLA-MVP-001 |
| Version | 2.0 — Execution Specification |
| Status | Proposed implementation baseline — PM approval required |
| Owner | Product Management |
| Audience | UI/UX, Frontend, Backend, QA, Operations |
| Date | 2026-12-04 |

## 1. Executive Summary

**Wasla is Marketplace-ready, but launches as Direct Retail.**

Initial launch: sell Wasla's own cosmetics products online in Egypt, with one warehouse and one seller. The goal is for customers to find, purchase, and receive products, and for Wasla to manage orders, inventory, and after-sales service. External merchants will not operate at this stage. The long-term vision is a multi-seller, multi-industry commerce platform focused on sustainable growth, balanced value, trust, and transparency.

This file is the single reference for the launch, consolidating the previous MVP documentation package into one self-contained file. Approved business decisions are distinguished from proposed design details. The AS-IS assessment is based on the earlier Cursor report, not a new repository inspection. This document does not constitute final approval of API contracts, database schemas, or time estimates.

## 2. Table of Contents

- [Business Model](#business-model)
- [Launch Scope and Current State](#product-scope)
- [Actors and Responsibilities](#actors)
- [Shared Design and Delivery Rules](#architecture)
- [Module Requirements and Tests](#modules)
- [Approved Business Decisions](#decisions)
- [Open Decisions](#pending)
- [Launch Readiness](#launch)



---

<a id="business-model"></a>

## 3. Business Model

| Field | Value |
|---|---|
| Document ID | WASLA-BMD-001 |
| Version | 1.0 |
| Status | Ready for Team Review |
| Owner | Product Management |
| Audience | UI/UX, Frontend, Backend, QA |
| Last updated | 2026-12-04 |

### 1. Objective

Launch Wasla with the simplest operational business model: direct online retail of cosmetics in Egypt, while preserving the long-term vision of a multi-seller, multi-industry platform. Selling does not depend on completing the Marketplace.

> Wasla is Marketplace-ready, but launches as Direct Retail.

### 2. Current Operating Model (MVP)

| Aspect | Decision |
|---|---|
| Sales model | Direct Retail (1P) |
| Seller | Wasla only |
| Initial market | Egypt |
| Initial industry | Beauty & Cosmetics |
| Sales channel | Online Only |
| Catalog | Centrally managed by the Catalog Team |
| Inventory | One warehouse managed by Wasla |
| Fulfillment and delivery | Wasla's responsibility |
| Primary revenue source | Direct product sales |

```mermaid
flowchart LR
    C[Catalog Team] --> P[Product Catalog]
    W[Wasla Seller] --> O[Price and Availability]
    P --> O
    O --> S[Online Store]
    S --> U[Customer]
    U --> R[Order]
    R --> H[Wasla Warehouse]
    H --> D[Delivery]
    D --> U
```

### 3. Actors and Responsibilities

| Actor | Primary responsibility |
|---|---|
| Guest | Browse products and proceed to the shopping experience according to account rules to be approved later |
| Customer | Shop, place orders, and track them |
| Admin | Manage the platform, policies, and permissions |
| Catalog Team | Manage brands, categories, products, and product information |
| Wasla Seller | Supply products and define selling information |
| Operations / Warehouse Team | Receive, store, and prepare products; monitor inventory |
| Delivery Operations | Manage order delivery |

These are business responsibilities, not a final list of technical roles or permissions. One employee may perform multiple responsibilities according to their permissions.

### 4. Launch Business Principles

- Maintain a single source of product information, with conceptual separation between catalog, selling, and inventory data.
- Wasla is the first seller; sales rules must not assume that it will remain the only seller forever.
- Display prices and costs transparently and manage inventory to prevent sales of unavailable quantities.
- Provide one primary order per customer purchase; by default, fulfill it from the central warehouse in a single shipment whenever possible.
- Do not build a merchant portal, settlement system, or complex policy engine before there is an actual need.

### 5. Future Model (TO-BE — Not MVP)

```mermaid
flowchart TD
    P[Wasla Platform] --> A[Wasla Seller - 1P]
    P --> B[External Sellers - 3P]
    A --> C[Shared Commerce Capabilities]
    B --> C
    C --> D[Catalog and Offers]
    C --> I[Inventory]
    C --> O[Orders]
```

Marketplace capabilities will be added gradually on top of the shared commerce foundation. This diagram is conceptual, not an ERD or a decision to create specific models.

#### Relevant Previous Decisions

| Reference | Decision | Application scope |
|---|---|---|
| BD-006 | Dynamic Merchant Eligibility | Future |
| BD-010 | Unified selling system for 1P and 3P, with different policies where needed | Design principle now; 3P operations in the future |
| BD-011 | Independent account per commercial registration, with an owner who invites members and assigns permissions | Future; restrictions on an individual owning multiple accounts remain unresolved |
| BD-012 | One Storefront per merchant with centralized management | Future; supersedes Multi-storefront |
| BD-013 | Catalog Team manages the catalog; search by name or barcode; product addition requests according to brand policy | Catalog management now; merchant flows in the future |
| BD-014 | Dynamic Pricing Policy | Wasla pricing now; merchant pricing controls in the future |
| BD-015 | Wasla-only storage; Merchant Drop-off and inbound appointments | Wasla warehouse now; merchant inbound shipments in the future; supersedes Hybrid Storage |
| BD-016 / BD-017 | Featured Offer with customer choice and configurable ranking policy | Future |
| BD-018 | Unified order with internal separation of merchant sales | Unified orders now; merchant separation in the future |
| BD-019 | One warehouse at launch, with room for expansion | One warehouse now; multiple warehouses in the future |
| BD-020 | Dynamic Commission | Future |
| BD-021 | Dynamic Storage Fees | Future |

Future decisions do not imply a commitment to implement them in the first release. Detailed fulfillment fees, delivery fees, and settlements have not yet been approved.

### 6. Remaining Launch Decisions

Discuss only when addressing the relevant module: payment methods, delivery rules and costs, mandatory login at purchase, cancellation, returns and refund procedures, and staff permissions. These details should not block delivery of independent modules that are ready.

### 7. Relationship to Other Sections

- Product vision (Executive Summary)
- [Product Scope](#product-scope)

This section summarizes the business decisions discussed so far. It does not constitute a direct code review or an approved technical design. The simplified launch scope takes precedence if it conflicts with future operating scope.

### Launch Scope Update
Operating baseline: Wasla is the sole seller in the MVP, with one warehouse; Marketplace operations are deferred. Refer to the decision register and release scope.


---

<a id="product-scope"></a>

## 4. Product Scope — Launch Scope

| Field | Value |
|---|---|
| Document ID | WASLA-PSR-001 |
| Version | 1.0 |
| Status | Ready for Team Review |
| Owner | Product Management |
| Audience | UI/UX, Frontend, Backend, QA |
| Last updated | 2026-12-04 |

### 1. First Release Objective

Launch Wasla's online store to sell its own products in Egypt from a single warehouse. Success means customers can find and buy available products, and Wasla can prepare and deliver orders and manage essential operations. Launch does not depend on activating external merchants.

### 2. Scope (MVP)

The following table represents the preliminary agreed scope at the capability level; details of each capability are approved when preparing its module specification.

| Capability | Minimum target |
|---|---|
| Guest Experience | Browse without registration; guest purchasing rules to be decided later |
| Authentication | Account creation, login, verification, and basic account management |
| Customer & Admin Management | Manage customer information and authorized staff access |
| Catalog | Brands, Categories, Products; support Variants according to actual needs and approved design |
| Search & Filters | Search and filter to find products |
| Pricing & Inventory | Selling price and available inventory for Wasla products in one warehouse |
| Shopping Cart | Add, update, and remove products and review the total |
| Checkout & Addresses | Delivery details, cost review, and order confirmation |
| Orders | Create orders and track their status as customer or administrator |
| Payments | One or more operational payment methods, subject to a subsequent business decision |
| Fulfillment & Delivery | Prepare, ship, and update order status |
| Returns & Refunds | Basic cancellation, return, and refund procedures according to approved policy |
| Launch Readiness | End-to-end testing, basic security, operational readiness, and deployment |

```mermaid
flowchart LR
    A[Browse and Search] --> B[Product Details]
    B --> C[Cart]
    C --> D[Checkout]
    D --> E[Order and Payment]
    E --> F[Fulfillment]
    F --> G[Delivery]
    G --> H[After-sales if needed]
```

This diagram represents the business-level purchasing journey; it does not establish the final technical sequence for payment and order creation.

### 3. What We Will Not Implement Now

- Merchant Registration / Onboarding / Invitations / Dashboard / Storefronts.
- Multi-merchant selling offers, Featured Offer, and offer ranking.
- Merchant Inbound Shipments and merchant inbound appointment scheduling.
- Commissions, Settlements, Storage Fees, and advanced fee policies.
- Multiple warehouses, inter-warehouse order allocation, internal transfers, and advanced shipment splitting.
- POS, Merchant ERP, Grocery, Restaurants, Services, Wholesale, and international expansion.
- Loyalty programs, personalization, advanced reporting, and complex campaigns unless a direct launch need is approved.

Deferring a capability does not mean removing existing implementations. Suitable existing functionality may be retained after review, without automatically expanding its scope.

### 4. AS-IS vs. MVP vs. Future

According to Cursor's previous project report (source code was not directly reviewed at this stage):

| Domain | AS-IS (reported) | MVP | Future |
|---|---|---|---|
| Authentication | Exists: phone, OTP, JWT, GuestUser | Review and complete requirements | Merchant and member accounts |
| Admin | Django Unfold and permissions | Basic operational management | Merchant portal and management |
| Catalog | Brand, Branch, Category, Product, Images, Reviews | Review and reuse suitable functionality | Merchant offers and product addition requests |
| Variants | Not present according to the report | According to approved needs | Category-specific extensions |
| Pricing & Inventory | Fields within Product | Selling and stock data for one seller and one warehouse | Multiple offers and warehouses |
| Cart / Checkout | Not present according to the report | Required | Marketplace extensions |
| Orders / Payments / Delivery | Not present according to the report | Required | Multi-merchant operations |
| Merchant Management | Not present according to the report | No external merchant operations | Required later |

This table does not establish the current code state after the report date; verify the state when starting each module. Do not assume Branch or any existing model should be removed before design approval.

### 5. Design Constraints

- Conceptually separate Product Catalog, Seller, Offer/Pricing, Inventory, and Orders without imposing predetermined table names, layers, or apps.
- Do not permanently bind the design to Wasla being the only seller; identify the minimum sale ownership information during module design.
- Support one warehouse in actual operations without implementing inter-warehouse allocation logic.
- Preserve the existing architecture, reuse suitable components, and avoid overengineering.
- Do not write code or modify project files before the relevant requirements and design are approved.

### 6. Team Delivery Plan

| Work Package | Content | Dependency / approval |
|---|---|---|
| WP-01 | Authentication, Guest, Customer, Admin | Analyze first |
| WP-02 | Catalog, Brands, Categories, Products, Search | Independent catalog requirements |
| WP-03 | Pricing, Inventory | Coordinate with catalog |
| WP-04 | Cart, Checkout, Addresses | Depends on availability and pricing |
| WP-05 | Orders, Payments, Delivery | Depends on purchasing journey |
| WP-06 | Returns, QA, Security, Deployment | Launch readiness |

```mermaid
flowchart TD
    A[Foundation] --> B[Catalog]
    B --> C[Pricing and Inventory]
    C --> D[Cart and Checkout]
    D --> E[Orders Payments Delivery]
    E --> F[Launch Readiness]
```

This is a proposed approval sequence, not a timetable or a restriction on parallel work. Teams may begin approved modules without waiting for all documentation to be completed. QA prepares tests alongside each module, not only at the end of the project.

### 7. Module Handoff Template

Start with one README.md containing the purpose and scope, AS-IS, MVP, Future, Actors, main and alternative scenarios and errors, Business Rules, UI/UX, Frontend and Backend requirements, Acceptance Criteria, Test Scenarios, and open decisions. Add separate files only when needed.

| Team | Required before implementation |
|---|---|
| UI/UX | Screens, flows, and success, error, and loading states |
| Backend | Business rules, approved design, and API contracts |
| Frontend | Screen behavior, API contracts, and response states |
| QA | Acceptance Criteria and test scenarios |

### 8. Launch Success Criterion

Primary metric: Successfully Completed Orders. No numerical targets are currently approved. Before launch, test a complete operational purchasing journey, verify prices, inventory, orders, and permissions, and ensure basic customer support procedures are available. Detailed acceptance criteria are approved within the modules.

### 9. Deferred Decisions

Payment methods, Guest Checkout rules, shipping, cancellation and return conditions, Variant details, model and API structure, and the timing of external seller activation. None of these decisions should be assumed settled merely because they appear in the scope.

### 10. Internal References

- [Business Model](#business-model)
- Product vision (Executive Summary)

This section defines a simplified launch scope, not a complete implementation specification.

### Launch Scope Update
Operating baseline: Wasla is the sole seller in the MVP, with one warehouse; Marketplace operations are deferred. Refer to the decision register and release scope.


---

<a id="actors"></a>

## 5. Actors & Stakeholders

| Field | Value |
|---|---|
| ID | WASLA-BUS-004 |
| Version | 1.0 |
| Status | Draft — Team Review |
| Owner | Product Management |
| Audience | UI/UX · Frontend · Backend · QA |

| Actor | MVP responsibility | Access boundaries |
|---|---|---|
| Guest | Browse and search | Public data only |
| Customer | Account, cart, and orders | Own data and orders only |
| Admin | Platform management | According to administrative permissions |
| Catalog Team | Catalog management | No financial access by default |
| Warehouse Team | Receiving, inventory, and fulfillment | Data necessary for fulfillment only |
| Operations | Monitor orders, delivery, and support | According to delegation |
| Finance | Payments, refunds, and reconciliation | Necessary financial data |
| System | Validation and status updates | Controlled automated operations |
| Merchant / Invited Staff | Deferred | No merchant portal in MVP |

The staff division above is a functional proposal; one person may perform several responsibilities. Do not automatically create a separate role for every row. QA, UI/UX, Frontend, and Backend are development stakeholders, not necessarily business users.


---

<a id="architecture"></a>

## 6. Shared Design and Delivery Rules

### Conceptual ERD

```mermaid
erDiagram
 SELLER ||--o{ OFFER : sells
 PRODUCT ||--o{ OFFER : described_by
 OFFER ||--o{ INVENTORY : stocked_as
 WAREHOUSE ||--o{ INVENTORY : holds
 CUSTOMER ||--o{ ORDER : places
 ORDER ||--|{ ORDER_ITEM : includes
 OFFER ||--o{ ORDER_ITEM : referenced_by
 ORDER ||--o{ PAYMENT : records
 ORDER ||--o{ SHIPMENT : fulfills
```
This is a proposed conceptual diagram, not a final database schema. One seller and one warehouse are operational. It does not mandate tables with these names or any specific API.


### Shared delivery rules

- Standardize API errors according to the existing project pattern after review; provide clear field errors; do not expose secrets in messages; use 401/403/404/409/429/5xx according to their meaning.
- Prices and inventory are server-authoritative; enforce permissions and ownership; use atomic transactions for critical operations and idempotency for orders and payments.
- Arabic and English interfaces according to launch needs; Loading/Empty/Error/Success states for every screen; mobile usability.
- Test the entire purchase journey, concurrent stock depletion, payment failure, network interruption, cancellation, refund, and unauthorized access; review performance, security, and backups before launch.
- No final tables, APIs, or time estimates without reviewing the code and coordinating with the team; do not expand dynamic policies now.




---

<a id="modules"></a>

## 7. Execution Specification — Implementation Reference

**How to use this specification:** Approved business rules in previous sections are binding; the following details are a proposed implementation baseline prepared for this document, not previously approved decisions. Design, review, and implementation of unaffected work may begin; the PM approves assumptions in one review before implementing affected work. Do not replace a working existing API simply because its name differs from this specification.

### 7.0 Proposed Operational Decisions to Reduce Meetings

| ID | Default for one-time review | If not approved |
|---|---|---|
| E01 | Guest browsing, cart and checkout without login; if the customer logs in, merge carts by adding quantities, showing shortages without silently dropping items | Defer cart merge and Checkout |
| E02 | COD only for the first release; no electronic integration until a provider is approved | Payment and final order flow |
| E03 | Fixed shipping fee for each enabled area in EGP, without automatic distance calculation | Checkout |
| E04 | Reserve stock when confirming the order within a transaction; release on cancellation before dispatch; deduct when handing the shipment over for delivery | Inventory/Orders |
| E05 | One Wasla price per SKU; EGP prices with two decimal places; no coupons or loyalty in MVP | Catalog/Pricing |
| E06 | Customer cancellation only before fulfillment begins; manual support request afterward; returns follow a legally approved policy before launch | Orders/Returns |
| E07 | Use Django Admin/Unfold for staff in MVP; do not build a separate admin dashboard unless the need is approved | Admin UI |
| E08 | Wasla staff manage delivery manually, with shipment references and status updates; no courier app or carrier integration in MVP | Delivery |
| E09 | AR/EN shopping interface; preserve existing data translations; support RTL | UI/Catalog |
| E10 | Do not publish final prices or invoices before Finance approves tax and invoicing rules; display all fees before confirmation | Checkout/Finance |
| E11 | Simple products have one sellable unit; variants only for products with actual options; unique internal SKU; barcode is not a unique key before data auditing | Catalog migration |
| E12 | Verified-purchase-only reviews after delivery as a proposed option; retain existing behavior or defer the change without blocking sales | Reviews |
| E13 | Appointments, areas, fees, and support details managed manually; no guessed production defaults | Launch |

### 7.0.1 Common Rules for All Screens and APIs

- The interface displays Loading / Empty / Error / Success / Disabled states; never display success before server confirmation; retain non-sensitive inputs on failure; offer safe retry on network interruption without duplicating the operation. Support RTL and LTR, keyboard navigation, field labels, and clear inline field messages.
- Every list supports pagination, stable sorting, and search where needed. The server enforces permissions and resource ownership even if the interface hides buttons. A guest token does not grant customer privileges. Do not include personal data in application logs.
- The following paths are **proposed contracts** for new functionality. Verify existing paths before finalizing them; Wasla's current response format according to the report is `status/message/data/errors/pagination`. Preserve the existing contract when extending it. Proposed success example: `{"status":true,"message":"OK","data":{},"errors":null}`; failure: `{"status":false,"message":"Quantity unavailable","data":null,"errors":{"quantity":["INSUFFICIENT_STOCK"]}}`. Agree on the type of status before integration and do not change it silently.
- HTTP: 200 read/update, 201 creation, 400 validation, 401 unauthenticated, 403 insufficient permission, 404 nonexistent or unowned resource, 409 inventory/version/state conflict, 429 rate limit exceeded, 503 service unavailable. The error codes below are proposed stable integration codes; messages are translatable. Never expose stack traces.
- Use Decimal for money, not float; all totals are calculated on the server; store times in UTC and display in Africa/Cairo; resource IDs come from the server; order confirmation, payment, and settlement operations support safe retry without duplication using an idempotency key. No negative inventory records. No physical deletion of data linked to historical orders.
- UI/UX delivers the listed screens with all states; Frontend integrates approved contracts; Backend implements permissions, validation, and transactions; QA executes each scenario row as a Given/When/Then test. Link team tasks, PRs, and test cases to scenario IDs.

### 7.0.2 Complete Customer Journey

```mermaid
flowchart TD
 A[Guest opens store] --> B[Browse or search]
 B --> C[Product and variant]
 C --> D[Cart]
 D --> E{Authenticated?}
 E -->|No| F[Login or register]
 F --> D
 E -->|Yes| G[Address and delivery quote]
 G --> H[Review total and COD]
 H --> I{Stock and price valid?}
 I -->|No| D
 I -->|Yes| J[Confirm once and reserve stock]
 J --> K[Order details]
 K --> L[Pick and pack]
 L --> M[Dispatch]
 M --> N{Delivered?}
 N -->|Yes| O[Record COD and completion]
 N -->|No| P[Delivery exception and return to warehouse]
 O --> Q[Support or return request]
```


---

### 01 — Authentication — AUTH

**AS-IS:** Phone-based registration, OTP, JWT, and GuestUser according to the Cursor report; verify existing contracts.

**Actors:** Guest, Customer, Admin/Staff, System. No external seller.

**Screens (UI/UX):** Login, Register, OTP, Forgot/Reset Password, Session expired, Logout; use the existing admin login.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| AUTH-01 | Guest without a token | Opens the store | Public browsing is available; create a guest identity only when needed for the cart |
| AUTH-02 | Guest with a valid unregistered phone number | Submits registration data | OTP challenge; do not activate the account before verification |
| AUTH-03 | Guest with a valid challenge | Enters the correct OTP | Exactly one account; login according to the existing contract |
| AUTH-04 | Guest with incorrect/expired OTP | Attempts verification | INVALID_OTP or OTP_EXPIRED; no activated account |
| AUTH-05 | Guest with an existing challenge | Resends OTP | Enforce cooldown and attempt limits; invalidate the previous code according to policy |
| AUTH-06 | Guest with an already registered phone | Attempts registration | Safe response without duplicate account creation; appropriate guidance without unnecessary disclosure |
| AUTH-07 | Customer with valid credentials | Logs in | Valid access/refresh tokens; redirect to the original page |
| AUTH-08 | Customer with incorrect credentials or a disabled account | Logs in | Generic rejection; no token |
| AUTH-09 | Customer with expired access token | Requests a resource | Refresh once, then retry the request; show Login if refresh fails |
| AUTH-10 | Customer with a previously used refresh token | Reuses it | Reject; no unauthorized new session |
| AUTH-11 | Guest who forgot their password | Requests reset and submits correct OTP | Update password and invalidate old sessions according to token_version |
| AUTH-12 | Customer | Logs out | Invalidate refresh token and clear local session data |
| AUTH-13 | Unauthorized staff | Opens administration | Deny with 403; customer account does not become a staff account |
| AUTH-14 | Guest repeatedly requesting OTP | Exceeds the limit | 429; no additional OTP sent |
| AUTH-15 | Any user | Network disconnects during login | Do not treat as logged in before a valid response; safe retry |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `POST /api/auth/register/` | phone,password, required profile fields | challenge_id or existing contract |
| `POST /api/auth/verify-otp/` | challenge_id,otp | user/session after verification |
| `POST /api/auth/login/` | phone,password | access,refresh |
| `POST /api/auth/token/refresh/` | refresh | access,refresh according to rotation policy |
| `POST /api/auth/logout/` | refresh | success |
| `POST /api/auth/password/reset/` | challenge_id,otp,new_password | success; reuse existing reset stages |

#### Data & invariants — proposed

Reuse existing User/GuestUser/OTP/JWT blacklist; do not store raw OTP; normalize phone numbers and enforce uniqueness according to the current policy. Do not migrate authentication to a new system.

Proposed values if no settings exist: OTP expires in 5 minutes, resend after 60 seconds, 5 attempts per challenge; review P08 before production. Current access/refresh lifetimes are 10 minutes/30 days according to the report.

#### Team handoff

UI: countdown and error states. FE: single-flight token refresh, secure token storage, and no password storage. BE: review OTP provider, throttling, and token_version. QA: two different accounts, replay, session expiry, and network loss.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 02 — User Management — USR

**AS-IS:** Profile, account deletion, and groups according to the report; addresses are unconfirmed.

**Actors:** Customer manages their own account; Admin manages accounts; Staff according to delegation.

**Screens (UI/UX):** Profile, Edit profile, Address list/form, Change password, Account deletion, Admin users.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| USR-01 | Customer | Opens profile | Own data only |
| USR-02 | Customer | Edits name or permitted fields | Save and display new values; no role changes |
| USR-03 | Customer | Adds a valid address | Own address becomes available at Checkout |
| USR-04 | Customer | Submits an incomplete address | 400 and field errors |
| USR-05 | Customer | Edits a previously used address | Update address book without modifying order snapshot |
| USR-06 | Customer | Deletes an address | Remove it from options; preserve previous orders |
| USR-07 | Customer A | Requests B's address | 404 without data disclosure |
| USR-08 | Authorized Admin | Disables an account | Prevent new sessions and protected access according to deactivation policy |
| USR-09 | Customer | Requests account deletion | Confirmation and re-verification; apply legal retention policy without deleting orders |
| USR-10 | Unauthorized staff | Changes role | 403 and no change |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET/PATCH /api/auth/profile/` | name, allowed fields | own profile |
| `GET/POST /api/addresses/` | name,phone,area_id,address_line,building, notes | own list/create |
| `PATCH/DELETE /api/addresses/{id}/` | allowed fields | owner only |
| `POST /api/auth/change-password/` | old_password,new_password | success |

#### Data & invariants — proposed

Address(id,user_id,recipient_name,phone,area_id,address_line,building,notes,is_default). Order address is an independent snapshot; an enabled area is required at Checkout, not merely to view the address book.

The phone used for login cannot be changed through an ordinary PATCH; phone changes require separate verification or are deferred. Limit to one default address per customer.

#### Team handoff

UI: accessible address form. FE: do not send owner_id. BE: object permissions and default address constraints. QA: test two accounts and editing/deleting a linked address.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 05 — Product Catalog & Search — CAT

**AS-IS:** Brand→Branch→Category→Product, MPTT, translations, ProductImage; price and inventory within Product; no variants according to the report.

**Actors:** Guest/Customer read; Catalog Team writes; Admin manages permissions and publishing.

**Screens (UI/UX):** Home, Brand/Category lists, Search, Filters, Product details/variants, Admin catalog list/edit/images/publish.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| CAT-01 | Guest | Opens home page | Published products only; active banners if present |
| CAT-02 | Guest | Searches by Arabic/English name | Relevant results with stable pagination; empty state when no results |
| CAT-03 | Catalog staff | Searches by barcode | Exact match and clear indication of multiple results if present |
| CAT-04 | Guest | Filters by brand/category/price | Results satisfy all filters; reset restores list |
| CAT-05 | Guest | Opens a published product | Images, description, brand, price, availability, and options |
| CAT-06 | Guest | Changes variant | Price, availability, and SKU update according to selected unit |
| CAT-07 | Guest | Opens a hidden product | 404; cannot add to cart |
| CAT-08 | Guest | Opens an out-of-stock product | Show Out of stock and disable adding to cart |
| CAT-09 | Catalog staff | Creates product with valid data | Draft hidden from customers |
| CAT-10 | Catalog staff | Publishes product with missing data | Reject and identify missing fields |
| CAT-11 | Catalog staff | Enters an existing barcode | Show conflict and review before creating a duplicate; do not assume uniqueness |
| CAT-12 | Catalog staff | Edits title/images | Public data updates from one source |
| CAT-13 | Admin | Deactivates product associated with orders | Remove from sale without deleting history |
| CAT-14 | Unauthorized staff | Writes to catalog | 403 |
| CAT-15 | Guest | Navigates pages with tied results | Stable ordering without duplicates due to ties |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/store/products/` | q,brand_id,category_id,min_price,max_price,page,page_size,sort | published list + pagination |
| `GET /api/store/products/{id}/` | lang | product,images,variants,price,availability |
| `GET /api/store/brands/` | page | active brands |
| `GET /api/store/categories/` | parent_id | active tree |
| `GET /api/search/` | q,page | public search |
| `POST/PATCH /api/store/products/…` | translated fields,category,brand relation per migration | staff only; reuse existing admin where possible |

#### Data & invariants — proposed

Product holds descriptive information; SellableUnit/SKU for each sellable unit; Offer(seller_id,unit_id,price,active) is unique per seller and unit; one Seller, Wasla. ProductImage links to a product or unit where needed. Do not remove Branch before auditing relationships, translations, and data.

Publishing a product requires a valid title, category, sellable unit, image, and valid price according to default E11; out-of-stock products may remain published. Define mandatory bilingual fields and barcode matching in P05/P11. No merchant product addition requests now.

#### Team handoff

UI: search interface, product details, and filter behavior; FE: debounce, cancel stale requests, pagination, and RTL; BE: audit MPTT, modeltranslation, N+1, and migration; QA: Arabic and English data, variants, duplicate barcodes, and publishing status.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 06 — Inventory & Pricing — INV

**AS-IS:** stock_quantity and default_price within Product; no ledger or reservation according to the report.

**Actors:** Warehouse Staff receive and adjust stock; authorized pricing staff set prices; Customer reads availability.

**Screens (UI/UX):** Admin stock list, receive stock, adjust stock, movement history, price edit, low stock.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| INV-01 | Warehouse staff with existing SKU | Records receipt of 20 units | Increase on_hand by 20 and record exactly one movement |
| INV-02 | Warehouse staff | Adjusts balance after stock count | Mandatory reason and before/after movement; reject balance below reserved |
| INV-03 | Pricing staff | Updates a valid price | Catalog displays new price; historical order unchanged |
| INV-04 | Pricing staff | Submits a negative price | 400 and no change |
| INV-05 | System with balance 5 and reserved 2 | Calculates availability | 3 sellable units |
| INV-06 | Two customers buying the last unit | Confirm concurrently | Only one succeeds; the other receives 409 |
| INV-07 | System with reserved order before dispatch | Cancels it | Release reservation once |
| INV-08 | Warehouse staff | Records dispatch | Deduct on_hand and reserved for the same quantity once |
| INV-09 | Warehouse staff | Receives a damaged return | Do not add to sellable stock |
| INV-10 | Unauthorized staff | Edits stock | 403 |
| INV-11 | System | Repeats receipt request using same key | No second movement or increase |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/admin/inventory/` | sku,page | on_hand,reserved,available |
| `POST /api/admin/inventory/receipts/` | sku_id,quantity,reference; Idempotency-Key | movement + balances |
| `POST /api/admin/inventory/adjustments/` | sku_id,delta,reason | movement + balances |
| `GET /api/admin/inventory/{id}/movements/` | page | history |
| `PATCH /api/admin/offers/{id}/` | price,active | updated offer |

#### Data & invariants — proposed

One active Warehouse; Stock(offer_id,warehouse_id,on_hand,reserved) unique pair; StockMovement(type,qty,reference,actor,time); Reservation(order_id,stock_id,qty,status). available=on_hand-reserved; 0<=reserved<=on_hand; atomic transactions and row locks in stable order.

External merchants and inbound appointments are deferred; manual internal receiving is sufficient. No direct balance changes bypassing the ledger. Operations defines expiry/batch policy for sensitive products before sale; do not offer expired batches.

#### Team handoff

UI: reason, balance, and movement fields. FE: display server-provided balances. BE: transactions, concurrency tests, and balance migration. QA: last unit, reserve and cancel, repeated dispatch, stock count during reservation.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 07 — Shopping Cart — CART

**AS-IS:** Not present according to the report.

**Actors:** Guest, Customer, System.

**Screens (UI/UX):** Cart page/drawer, empty, quantity controls, unavailable/changed-price warning, login merge result.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| CART-01 | Guest with available product | Adds one unit | Create cart owned by guest token and display total |
| CART-02 | Customer with existing SKU | Adds another quantity | Increase quantity without duplicate line |
| CART-03 | Customer | Changes quantity to 3 | Set quantity to 3 and calculate price |
| CART-04 | Customer | Submits zero or negative quantity | 400; deletion has a separate endpoint |
| CART-05 | Customer | Exceeds available quantity | 409 and available_quantity; cart unchanged |
| CART-06 | Customer | Deletes last line | Empty cart and zero total |
| CART-07 | Customer | Clears cart | Delete only their own lines |
| CART-08 | Guest has a cart and Customer has a cart | Logs in | Merge once, sum quantities, show conflicts without silently dropping items |
| CART-09 | Customer with changed price | Views cart | Current price with warning before confirmation |
| CART-10 | Customer with deactivated product | Views cart | Non-purchasable line; prompt to remove or correct it |
| CART-11 | Customer A | Attempts to edit cart B | 404 |
| CART-12 | Customer experiencing timeout | Retries addition with same key | No duplicate quantity |
| CART-13 | Guest with expired token | Requests cart | Expiry message/new identity; do not retrieve another guest's cart |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/cart/` | guest token or JWT | items,subtotal,currency,issues,version |
| `POST /api/cart/items/` | offer_id,quantity; Idempotency-Key | cart updated |
| `PATCH /api/cart/items/{id}/` | quantity | cart updated |
| `DELETE /api/cart/items/{id}/` | — | cart updated |
| `DELETE /api/cart/items/` | — | empty cart |

#### Data & invariants — proposed

Cart(owner_user XOR guest_id,version); CartItem(cart_id,offer_id,quantity) unique cart/offer. Current price from Offer; no stock reservation in cart. Increment cart version on changes.

E01 merge proposal: if summed quantities exceed available stock, retain the line with an issue and request a quantity adjustment; no checkout until resolved. Convert guest cart atomically once at login.

#### Team handoff

UI: line details, price, availability, and warnings. FE: disable button during request, update cart from response, retry with same key. BE: owner isolation and merge. QA: guest/customer, race conditions, and price changes.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 08 — Checkout — CHK

**AS-IS:** Not present according to the report.

**Actors:** Registered customer, guest with a valid guest session, system.

**Screens (UI/UX):** Address selection, delivery quote, payment selection, review order, confirmation, changed cart/errors.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| CHK-01 | Guest with nonempty cart and valid guest token | Opens Checkout | Enter inline delivery address and complete COD checkout without login |
| CHK-02 | Customer with empty cart | Starts Checkout | Reject and redirect to cart |
| CHK-03 | Customer with address in enabled area | Requests quote | subtotal,delivery,tax according to policy,total and currency |
| CHK-04 | Customer with address outside coverage | Requests quote | DELIVERY_UNAVAILABLE; no order |
| CHK-05 | Customer | Uses someone else's address | 404 |
| CHK-06 | Customer | Selects disabled payment method | 400 PAYMENT_METHOD_UNAVAILABLE |
| CHK-07 | Customer with valid quote | Confirms COD | One primary order, stock reservation, and payment pending |
| CHK-08 | Customer with changed price/quantity | Confirms old quote | 409 CHECKOUT_CHANGED with details and new review; no order |
| CHK-09 | Customer with changed cart version | Confirms | 409; do not silently purchase old cart |
| CHK-10 | Customer double-clicks or experiences timeout | Retries same key and payload | Same order_id without second reservation |
| CHK-11 | Customer | Reuses key with different payload | 409 IDEMPOTENCY_CONFLICT |
| CHK-12 | System database failure | Fails before commit | Roll back order, reservation, and cart; safe retry |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `POST /api/checkout/quote/` | address_id (registered) or shipping_address (guest); payment_method,cart_version | quote_id,expires_at,items,subtotal,delivery_fee,tax,total,currency |
| `POST /api/checkout/confirm/` | quote_id; Idempotency-Key | order_id,order_number,status,payment_status,total |

#### Data & invariants — proposed

Quote is linked to a registered customer or guest session, cart version, saved or inline address snapshot, fees, and prices; validity is 15 minutes. Order snapshot for each line, address, and fees. Idempotency scoped to checkout owner+operation+key with payload hash. Guest session expiration does not remove completed orders.

COD confirmation within one transaction: validate quote/cart/active offers, lock stocks, reserve, create order/payment, close cart; do not clear cart before commit. If any cost changes, request new approval.

#### Team handoff

UI: clear total before confirmation. FE: preserve key for same attempt and handle 409. BE: transaction, snapshot, and validation. QA: double-submit, last unit, changed fees, rollback.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 09 — Orders — ORD

**AS-IS:** Not present according to the report.

**Actors:** Customer accesses own orders; Operations/Warehouse according to role; Admin accesses all orders; Finance accesses payment data.

**Screens (UI/UX):** Order confirmation, order history/detail, timeline, cancel dialog, Admin order list/detail/status.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| ORD-01 | Customer with successful order | Opens history | One order with number, total, and status |
| ORD-02 | Customer A | Requests B's order | 404 |
| ORD-03 | Operations with confirmed order | Starts fulfillment | processing with actor/time |
| ORD-04 | Warehouse with processing order | Finishes packing | packed only after verifying lines and quantities |
| ORD-05 | Operations with packed order | Hands over for delivery | shipped and one inventory deduction movement |
| ORD-06 | Operations with shipped order | Records delivery | delivered; payment status remains independent until collection is proven |
| ORD-07 | Customer with confirmed order | Cancels before processing | cancelled and reservation released once |
| ORD-08 | Customer with processing/shipped order | Attempts cancellation | Reject with support link according to E06 |
| ORD-09 | Staff | Attempts delivered→processing transition | 409 INVALID_TRANSITION |
| ORD-10 | Customer | Opens order after product title/price changes | Original snapshot preserved |
| ORD-11 | Operations | Repeats status update with same key | No second event or stock movement |
| ORD-12 | System with paid/delivered order | Reprocesses cancellation | No duplicate refund or release |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/orders/` | page,status | own orders |
| `GET /api/orders/{id}/` | — | snapshot,items,timeline,shipment,payment status |
| `POST /api/orders/{id}/cancel/` | reason; key | cancelled or conflict |
| `GET /api/admin/orders/` | status,date,q,page | authorized list |
| `POST /api/admin/orders/{id}/transition/` | target_status,reason,reference; key | updated order + event |

#### Data & invariants — proposed

Order(customer_id,number,status,currency,subtotal,delivery_fee,tax,total,address_snapshot,created_at); OrderItem(order_id,offer_id,seller_id,sku_snapshot,title_snapshot,unit_price,qty,total); OrderEvent(from,to,actor,time,reason). Preserve seller_id for future use; no MerchantOrder now.

Proposed states: confirmed→processing→packed→shipped→delivered; customer cancellation from confirmed only; handle shipping failures through Delivery rather than arbitrary state changes. Administrative changes are documented.

#### Team handoff

UI: timeline and translated states. FE: display actions according to state and permissions; BE: one transition service; QA: every allowed and disallowed transition and order isolation.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 10 — Payments — PAY

**AS-IS:** Not present according to the report.

**Actors:** Customer selects payment; Finance confirms collection and reconciliation; System.

**Screens (UI/UX):** COD choice, Payment status, Admin collection/reconciliation, refund status where needed.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| PAY-01 | Customer with COD available | Confirms order | payment pending, not paid |
| PAY-02 | Finance with proof of collection | Records matching amount | paid with reference and collection time |
| PAY-03 | Finance | Records different amount | 409 AMOUNT_MISMATCH; manual review |
| PAY-04 | Finance | Repeats same collection reference | No duplicate collection |
| PAY-05 | Customer | Sends paid=true | Ignore/reject; no financial change |
| PAY-06 | Operations with order cancelled before collection | Views payment | cancelled/uncollected; no fictitious refund |
| PAY-07 | Finance with approved paid return | Records refund | Independent refund record; amount does not exceed collected amount |
| PAY-08 | Non-Finance staff | Attempts to change payment status | 403 |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/orders/{id}/payment/` | — | method,status,amount,currency |
| `POST /api/admin/payments/{id}/collect/` | amount,reference; key | paid |
| `GET /api/admin/payments/` | status,date,page | authorized list |
| `POST /api/admin/payments/{id}/refunds/` | amount,reason,reference; key | refund record |

#### Data & invariants — proposed

Payment(order_id,method,amount,currency,status,collection_reference,paid_at); Refund(payment_id,amount,status,reference). Reference uniqueness within the channel. total refunds <= collected.

E02 proposes COD only; electronic gateway is deferred. Do not store cards. Do not mark an order paid simply because it was delivered without evidence of collection; Finance reconciles the total before closing.

#### Team handoff

UI: payment status separate from order status. FE: do not generate success independently. BE: financial constraints and audit log. QA: incorrect amount, duplicate reference, refund without collection.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 11 — Fulfillment & Delivery — DEL

**AS-IS:** Not present according to the report; one warehouse is approved.

**Actors:** Warehouse Staff, Operations, Customer.

**Screens (UI/UX):** Pick list, Pack confirmation, dispatch, shipment detail/tracking, delivery exception, zone settings.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| DEL-01 | Warehouse with confirmed order | Starts picking | List of SKUs and quantities from the reserved order |
| DEL-02 | Warehouse with actual quantity shortage | Reports exception | Stop fulfillment and escalate to Operations; do not silently ship an incomplete order |
| DEL-03 | Warehouse | Confirms packing | packed with number of packages |
| DEL-04 | Operations with packed order | Creates shipment | One reference per order in the proposed MVP; no duplication |
| DEL-05 | Operations | Records dispatch | shipped with time, reference, and tracking if available |
| DEL-06 | Customer | Opens tracking | Shipment status and actual available delivery times only |
| DEL-07 | Operations | Records failed delivery attempt | delivery_failed with reason and option to retry |
| DEL-08 | Operations | Retries delivery | Update attempt without deducting stock again |
| DEL-09 | Operations | Confirms return-to-warehouse | received after inspection; restock accepted units only |
| DEL-10 | Operations | Records delivered | Delivery time; record collection independently |
| DEL-11 | Admin | Disables an area | No new quote; previous orders remain unchanged |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/admin/fulfillment/queue/` | status,page | pickable orders |
| `POST /api/admin/orders/{id}/pack/` | packages,verified_items | packed |
| `POST /api/admin/orders/{id}/shipment/` | reference,carrier optional | shipment |
| `POST /api/admin/shipments/{id}/events/` | status,reason,reference; key | shipment/order updated atomically where applicable |
| `GET /api/orders/{id}/shipment/` | — | customer-visible status |
| `GET/POST/PATCH /api/admin/delivery-zones/…` | name,fee,active | authorized configuration |

#### Data & invariants — proposed

Shipment(order_id,reference,status,carrier,dispatched_at,delivered_at); ShipmentEvent; DeliveryZone(name,fee,active). One warehouse; no automatic routing or warehouse transfers.

Shipment: pending→packed→dispatched→delivered or delivery_failed→retry/returned. Physical returns do not replenish stock until inspection. Operations defines attempt time limits and coverage rules.

#### Team handoff

UI: queue dashboard and exception states. FE: display timeline and shipment information from server. BE: link order/shipment/stock events. QA: failure, repeated dispatch, redelivery, and return receipt.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 12 — Returns & Refunds — RET

**AS-IS:** Not present according to the report.

**Actors:** Customer accesses own orders only; Support/Operations reviews; Warehouse inspects; Finance refunds.

**Screens (UI/UX):** Return request, reason/quantity, tracking, Admin review/inspection, refund record.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| RET-01 | Customer with delivered order | Requests return for a line and quantity | request pending according to approved policy |
| RET-02 | Customer | Requests quantity greater than purchased minus previously returned quantity | 400/409 |
| RET-03 | Customer | Requests outside return window or for ineligible product | Explain rejection reason according to approved legal policy |
| RET-04 | Support | Approves or rejects | Status and reason; notify customer |
| RET-05 | Warehouse | Receives and inspects | Record quantity and condition; only accepted sellable units return to inventory |
| RET-06 | Finance with paid order and approved return | Records refund | Approved amount not exceeding amount collected; independent reference |
| RET-07 | Finance | Reuses refund key | No duplicate refund |
| RET-08 | Customer | Attempts return request for an order they do not own | 404 |
| RET-09 | Support | Arbitrarily changes a closed request | 409; documented correction flow |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `POST /api/orders/{id}/returns/` | items:[order_item_id,quantity],reason | return_id,status |
| `GET /api/returns/{id}/` | — | own return detail |
| `POST /api/admin/returns/{id}/review/` | decision,reason | approved/rejected |
| `POST /api/admin/returns/{id}/receive/` | items,condition,accepted_qty | inspection and stock movement |
| `POST /api/admin/payments/{id}/refunds/` | amount,reference,reason; key | refund |

#### Data & invariants — proposed

ReturnRequest(order_id,status,reason); ReturnItem(order_item_id,qty,accepted_qty,condition); separate Refund. Constraint: total returned quantities <= sold quantity.

Do not assume a statutory time limit or cosmetics exceptions; P04 must be approved before launch. MVP supports manual refund management and recording evidence, without automated integration.

#### Team handoff

UI: clear reasons and states. FE: display server-determined eligibility. BE: prevent exceeding quantity and amount. QA: partial return, damage, rejection, duplicate refund.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 18 — Platform Administration — ADM

**AS-IS:** Unfold, groups/permissions, and catalog, customer, and staff dashboards according to the report.

**Actors:** Admin, Catalog Staff, Warehouse Staff, Operations, Finance; Customer prohibited.

**Screens (UI/UX):** Existing Unfold dashboard, Users/Groups, Catalog, Stock, Orders, Payments, Delivery Zones, Returns, Audit.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| ADM-01 | Admin | Creates staff member and assigns group | Limited permissions according to job function |
| ADM-02 | Catalog Staff | Opens financial area | 403 |
| ADM-03 | Warehouse Staff | Opens stock and adjusts it with reason | Allow and record actor/time/reason |
| ADM-04 | Finance | Opens collection data | Allow without catalog modification |
| ADM-05 | Operations | Updates order to permitted state | Record event |
| ADM-06 | Admin | Disables staff member | Prevent admin access and sessions according to policy |
| ADM-07 | Staff | Edits unauthorized setting | 403 even through direct URL |
| ADM-08 | Admin | Reviews audit log | View log without secrets or OTP |
| ADM-09 | Customer | Opens /admin/ | No access |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /admin/` | staff session | existing Unfold |
| `Django Admin groups/users` | role membership | reuse existing forms |
| `GET /api/admin/audit/` | actor,action,date,page | admin only if an API interface is needed |

#### Data & invariants — proposed

Reuse User, Group, Permission; AuditEvent(actor,action,target_id,time,reason,metadata sanitized) for sensitive actions if no adequate alternative exists.

Do not build a merchant dashboard or RBAC engine; use simple group-based permissions; no customer-side grants; no shared accounts. Staff operations use CSRF protection according to Django Sessions.

#### Team handoff

UI: customize Unfold only when necessary. FE: no separate admin frontend according to E07. BE: review permissions, admin forms, and audit. QA: test each role through the interface and direct URLs.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

---

### 14/15/17/19 — Supporting Capabilities — SUP

**AS-IS:** Ads, Reviews, flags, and some reward fields exist according to the report; Notifications/Analytics are unconfirmed.

**Actors:** Catalog Staff, Customer, Admin, System.

**Screens (UI/UX):** Home banners, reviews list/form if enabled, order status notifications, admin basic metrics.

#### Use cases / Acceptance tests

| ID | Actor + Given | When | Then / QA expected result |
|---|---|---|---|
| SUP-01 | Catalog Staff | Publishes valid advertisement | Display during active period; hide inactive ads |
| SUP-02 | Customer | Opens advertisement | Navigate to valid destination; no broken link |
| SUP-03 | Eligible Customer according to E12 | Submits rating 1–5 | One review per product/customer according to existing behavior |
| SUP-04 | Ineligible Customer | Submits review when verified purchase is enabled | Reject without modification |
| SUP-05 | Customer A | Edits B's review | 404/403 |
| SUP-06 | System | Confirms order | One notification if channel enabled; failure does not cancel order |
| SUP-07 | System | Resends event | Deduplicate; no duplicate messages |
| SUP-08 | Admin | Displays completed order count | Count delivered/completed according to approved definition and period |
| SUP-09 | Admin | Displays sales | Separate sales from collections and returns; do not describe revenue as net profit |

#### API contracts — proposed

| Method / Path | Input | Result / constraints |
|---|---|---|
| `GET /api/store/ads/` | — | active ads |
| `GET/POST /api/store/reviews/` | product_id,rating,comment | existing contract; permission checks |
| `GET /api/admin/reports/summary/` | from,to | completed orders, sales, collections, returns if enabled |

#### Data & invariants — proposed

Reuse Ad and ProductReview. Unique notification event key where needed; no separate notification platform. Reports rely on orders and payments rather than unreliable counters.

Existing basic ads/reviews should be reviewed without blocking launch; no promotions engine, loyalty points, paid advertisements, or advanced analytics. Continue existing email/OTP; order notification channel depends on operations.

#### Team handoff

UI: ad/review/tracking states. FE: do not display fictitious discounts. BE: review existing functionality and simple aggregation. QA: review uniqueness, visibility, and report totals.

**Done:** All scenarios above pass, permissions and error tests are documented, and Backend and Frontend contract compatibility is approved.

### 7.1 Future Modules — Outside Current Assignment

03 Merchant Management, 04 Storefronts, 13 Commissions & Settlements, 16 Loyalty & Rewards: no screens, APIs, or jobs for these in MVP. Previous decisions are retained in the business register. No merchant locations or multi-storefront. When merchants are added later, permissions, invitations, inbound shipments, settlements, and Featured Offer will be added on top of the shared foundation; do not activate them now.

### 7.2 Shared Data Relationships (Proposed Design, Not an Approved Migration)

```mermaid
erDiagram
 SELLER ||--o{ OFFER : sells
 PRODUCT ||--|{ SELLABLE_UNIT : contains
 SELLABLE_UNIT ||--o{ OFFER : offered_as
 OFFER ||--o{ STOCK : stored_as
 WAREHOUSE ||--o{ STOCK : holds
 STOCK ||--o{ STOCK_MOVEMENT : records
 USER ||--o{ ADDRESS : owns
 CART ||--o{ CART_ITEM : contains
 OFFER ||--o{ CART_ITEM : selected
 USER ||--o{ ORDER : places
 ORDER ||--|{ ORDER_ITEM : contains
 ORDER_ITEM ||--o{ RESERVATION : reserves
 STOCK ||--o{ RESERVATION : allocated
 ORDER ||--o{ PAYMENT : records
 ORDER ||--o{ SHIPMENT : fulfills
 ORDER ||--o{ RETURN_REQUEST : receives
 PAYMENT ||--o{ REFUND : refunds
```

**Migration gate:** Inventory existing models, fields, and paths; create Wasla Seller and initial warehouse; backfill sellable units, offers, and balances from existing products; verify counts, prices, translations, and Branch relationships before changing reads; test migration on a staging copy; do not delete old fields before approval of rollback plan and consumer compatibility. Do not automatically execute migrations based on this document.

### 7.3 Integrated Contract Example (Proposed)

```json
{"offer_id": 42, "quantity": 2}
```

Cart response (example: 2 × 150 EGP):

```json
{"status": true, "message": "OK", "data": {"version": 4, "currency": "EGP", "items": [{"id": 7, "offer_id": 42, "quantity": 2, "unit_price": "150.00", "line_total": "300.00", "available_quantity": 5, "issues": []}], "subtotal": "300.00"}, "errors": null}
```

Hypothetical quote example, with tax treated as included in the price solely for illustration, not as a financial decision:

```json
{"address_id": 12, "payment_method": "cod", "cart_version": 4}
```

```json
{"status": true, "message": "OK", "data": {"quote_id": "q-demo", "subtotal": "300.00", "delivery_fee": "40.00", "total": "340.00", "currency": "EGP", "expires_at": "2026-12-04T20:15:00Z"}, "errors": null}
```

Confirm: `POST /api/checkout/confirm/` + header `Idempotency-Key: demo-unique-key` + body `{"quote_id":"q-demo"}`.

```json
{"status": true, "message": "Order confirmed", "data": {"order_id": 101, "order_number": "W-101", "status": "confirmed", "payment_status": "pending", "total": "340.00", "currency": "EGP"}, "errors": null}
```

### 7.4 End-to-end QA — Release gates

| ID | Fixture / Steps | Expected |
|---|---|---|
| E2E-01 | Guest browses AR then EN, adds available SKU, registers and verifies account, selects covered address and confirms COD | Correctly merged cart, one order, correct reservation, matching total, pending payment |
| E2E-02 | E2E-01 order: fulfillment, packing, dispatch, delivery, collection | One deduction movement, correct timeline, paid after proof of collection, completed KPI counted once |
| E2E-03 | Two accounts attempt to buy last unit concurrently | Only one order, nonnegative stock, other customer sees conflict |
| E2E-04 | Timeout after commit, then retry with same key | Same order number and reservation; no duplication |
| E2E-05 | Price changes after quote | Reject old confirmation; display new price for approval |
| E2E-06 | Cancel order before fulfillment and repeat cancellation | One release; no refund if not collected |
| E2E-07 | Delivery fails, then retry or return to warehouse | No second deduction; restock only after inspection |
| E2E-08 | Approved partial return for paid order | Correct quantity, refund does not exceed collected amount, historical record preserved |
| E2E-09 | User A attempts to read/edit B's address, cart, and order | Reject every attempt without disclosure |
| E2E-10 | Catalog staff attempts to change collection; customer attempts admin access | 403 or authentication denial; no change |
| E2E-11 | Restart during retry and backup/restore on staging | Orders, inventory, and payments remain consistent; recovery evidence |
| E2E-12 | Slow/failed API, RTL, and small screen | No false success or duplication; understandable message; essential field not clipped |

### 7.5 Work Packages — Team Assignments

| Package | UI/UX + FE | Backend | QA | Dependency |
|---|---|---|---|---|
| WP01 | AUTH/USR screens | audit existing auth + addresses | AUTH/USR | Independent of payment |
| WP02 | CAT screens/admin | catalog audit + offer/stock migration design | CAT | E11/P11 approval |
| WP03 | cart + stock admin | INV/CART | INV/CART | WP02 contracts |
| WP04 | Checkout/Order details | CHK/ORD/PAY | CHK/ORD/PAY/E2E01–06 | E01–06 + WP03 |
| WP05 | shipment/return/support | DEL/RET/ADM | DEL/RET/ADM | WP04 + policy P04 |
| WP06 | existing support screens | SUP + deployment/security | E2E01–12 | all critical paths |

No invented delivery dates; Tech Lead estimates effort after reviewing code. For each package: UI/UX flow review, contract review, PR, migration test if needed, QA evidence, PM acceptance. Do not begin development of work dependent on an unapproved decision, but the rest of the team may start independent work immediately.

---

<a id="decisions"></a>

## 8. Business Decision Register

| Field | Value |
|---|---|
| ID | WASLA-BUS-005 |
| Version | 1.0 |
| Status | Draft — Team Review |
| Owner | Product Management |
| Audience | UI/UX · Frontend · Backend · QA |

| ID | Decision | Status / scope |
|---|---|---|
| BD-001 | Hybrid identity | Strategically approved |
| BD-002 | Global vision | Approved for the future |
| BD-003 | Mission | Approved |
| BD-004/005 | Market opportunities / pillars | Preliminary acceptance; validation required |
| BD-006 | Dynamic merchant eligibility | Future |
| BD-007 | Best overall value | Approved |
| BD-008 | Sustainable growth | Approved |
| BD-009 | Completed orders, then repeat orders | Approved |
| BD-010 | Unified seller concept | Design foundation |
| BD-011 | Independent account per registration and invitations | Future; restrictions on individual ownership of multiple accounts unresolved |
| BD-012 | Single storefront | Future; supersedes multi-storefront |
| BD-013 | Catalog team + brand policies | Catalog now; merchant requests in the future |
| BD-014 | Dynamic pricing | Wasla pricing now; merchant policies deferred |
| BD-015 | Wasla warehousing only / merchant drop-off | Wasla warehouse now; merchant inbound shipments deferred |
| BD-016/017 | Featured offer + dynamic selection | Future |
| BD-018 | Unified customer order | One order now; merchant separation in the future |
| BD-019 | Single warehouse launch | Approved |
| BD-020/021 | Dynamic commission/storage fees | Future |
| MVP-001 | Direct retail first / marketplace-ready | Approved; latest governing scope decision |

Superseded decisions: Multi-storefront, Merchant Locations, and Hybrid Storage. Do not automatically reactivate them in the design. Fulfillment fees have not been approved.


---

<a id="pending"></a>

## 9. Pending Decisions — One Joint Review

| Field | Value |
|---|---|
| ID | WASLA-BUS-006 |
| Version | 1.0 |
| Status | Draft — Team Review |
| Owner | Product Management |
| Audience | UI/UX · Frontend · Backend · QA |

| ID | Decision required | Proposed assumption for review | Impact if unresolved |
|---|---|---|---|
| P01 | Guest checkout | Checkout without login using a valid guest token and inline shipping address; registered checkout remains supported | Checkout |
| P02 | Payment methods | COD initially if operationally approved; electronic provider later | Payments |
| P03 | Shipping fees/coverage | Manageable areas and fixed fees | Checkout/Delivery |
| P04 | Returns/cancellation/refund | Published policy and legal review before launch | Orders/Returns |
| P05 | Variants/barcodes | Design according to actual sizes and colors | Catalog |
| P06 | Stock reservation | Atomic reservation at confirmation, released on failure/cancellation | Inventory |
| P07 | Staff permissions | Least privilege using existing capabilities | Admin |
| P08 | OTP provider/limits | Review existing implementation and test production | Authentication |
| P09 | Tax/invoice | Finance approval and legal requirements | Checkout/Orders |
| P10 | Delivery provider | Define operating method or integration | Delivery |
| P11 | Product migration | Review Branch and existing data without automatic deletion | Catalog |
| P12 | Merchant identity overlap | Deferred | Merchant |
| P13 | Fulfillment fees/settlements | Deferred | Finance |

Assumptions are not approvals. The PM and responsible stakeholders review them together in one session; they do not prevent independent work from starting.


---

<a id="launch"></a>

## 10. Launch Readiness — Release Acceptance Checklist

Proposed pre-launch verification checklist, consolidating common acceptance rules without introducing new scope:

- [ ] Browsing, search, product display, prices, and availability work in the approved language(s).
- [ ] Account creation, login, verification, and customer data protection work according to approved policy.
- [ ] Cart, checkout revalidation, and total cost display work correctly.
- [ ] Create an order only once on repeated network requests and prevent overselling.
- [ ] Implement approved payment method and test failure, refunds, and prevention of duplicate collection.
- [ ] Fulfill a real warehouse order and record dispatch and delivery.
- [ ] Test order cancellation and returns according to approved policy.
- [ ] Admin, inventory, catalog, and finance permissions are isolated according to delegation.
- [ ] Security, performance, backup, and deployment tests are complete according to team-approved standards.
- [ ] Open decisions required for launch are approved, and no critical blocker remains unresolved.

**Success metric:** Successfully Completed Orders, while monitoring customer satisfaction and profitability. No numerical targets have been approved yet.

### Document Notes

The Business Model, Product Scope, Actors, decision register, and module contents from the previous Wasla package have been consolidated. Strategic analysis and market research have been limited to launch-related content; market research remains preliminary and is not field-validated. Merchant details are retained only as deferred scope. Module order is not a binding timetable. Detailed design is approved after code review, without automatically rebuilding existing functionality.
