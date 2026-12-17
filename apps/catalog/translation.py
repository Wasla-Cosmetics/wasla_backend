from modeltranslation.translator import TranslationOptions, register

from apps.catalog.models import Ad, Brand, Category, Product, Store


@register(Brand)
class BrandTranslationOptions(TranslationOptions):
    fields = ("title",)


@register(Store)
class StoreTranslationOptions(TranslationOptions):
    fields = ("title",)


@register(Ad)
class AdTranslationOptions(TranslationOptions):
    fields = ("title", "subtitle")


@register(Category)
class CategoryTranslationOptions(TranslationOptions):
    fields = ("title",)


@register(Product)
class ProductTranslationOptions(TranslationOptions):
    fields = ("title", "description")
