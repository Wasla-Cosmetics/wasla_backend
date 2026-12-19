# Wasla Store

Wasla's catalog language defines how products, prices, and customer-facing
offers are understood across the storefront.

## Catalog Ownership

**Brand**:
The customer-facing brand assigned directly to products.
_Avoid_: Manufacturer

**Store**:
A catalog storefront linked to one or more Categories.
_Avoid_: Branch, Outlet

**Category**:
A node in the shared product hierarchy. A Category belongs to one or more
Stores, and its parent and children do not need to belong to the same Stores.
_Avoid_: Global category, Single-store category

**Product**:
A sellable catalog item assigned to one Category and one Brand.
_Avoid_: Product listing

**Primary product image**:
The image stored directly on a Product and used as its main storefront image.
_Avoid_: Base image

**Additional product image**:
One of zero or more ProductImage records that form the rest of a Product's
gallery.
_Avoid_: Secondary base image

## Pricing

**Default price**:
The current selling price a customer pays for a product.
_Avoid_: Base price, regular price

**Compare-at price**:
An optional higher reference price displayed alongside the default price to
communicate a reduction.
_Avoid_: Old price, original price

**Discount percentage**:
The reduction from the compare-at price to the default price, expressed as a
percentage. A product without a compare-at price has no discount.
_Avoid_: Stored discount, discount rate

## Localization

**Response language**:
The language selected by `Accept-Language` for translated response fields.
The special value `all` exposes every configured translation on catalog list
and search responses.

**Search language**:
Catalog search and translated filters always inspect every configured
translation. It is independent of the response language.
