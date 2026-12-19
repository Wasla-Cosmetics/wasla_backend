"""Wasla bilingual demo catalog (500 products). Copy into apps/core/management/commands/.

Run: python manage.py seed_catalog
Optional: --no-images, --password
Only local/dev. Existing rows are not overwritten. No migrations required.
Brand and range names are illustrative; sizes, shades, prices and availability are
synthetic and not verified retailer listings. Generated images are demo artwork.
"""

import hashlib
import os
import random
import textwrap
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from typing import Any

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.utils import translation

from apps.accounts.models import GuestUser, User, guest_user_expiration
from apps.catalog.models import (
    Ad,
    Brand,
    Category,
    Product,
    ProductImage,
    ProductReview,
    Store,
)

# Root, leaf (EN/AR), and category-specific shopping descriptions (EN/AR).
CATEGORIES = {
    "lipstick": (
        "Makeup",
        "المكياج",
        "Lipstick",
        "أحمر الشفاه",
        "Adds buildable lip color for everyday and evening looks.",
        "يمنح الشفاه لونًا قابلًا للتكثيف للإطلالات اليومية والمسائية.",
    ),
    "gloss": (
        "Makeup",
        "المكياج",
        "Lip Gloss & Tints",
        "ملمع وصبغات الشفاه",
        "Adds a glossy or tinted finish to lips; wear alone or over lip color.",
        "يضفي لمسة لامعة أو ملونة على الشفاه ويستخدم منفردًا أو فوق أحمر الشفاه.",
    ),
    "foundation": (
        "Makeup",
        "المكياج",
        "Foundation",
        "كريم الأساس",
        "Designed to even the appearance of skin tone; blend over prepared skin.",
        "يساعد على توحيد مظهر لون البشرة ويُدمج على البشرة بعد تجهيزها.",
    ),
    "concealer": (
        "Makeup",
        "المكياج",
        "Concealer",
        "خافي العيوب",
        "Targeted coverage for under-eye areas and visible imperfections.",
        "تغطية موضعية لمنطقة أسفل العين والعيوب الظاهرة.",
    ),
    "blush": (
        "Makeup",
        "المكياج",
        "Blush",
        "أحمر الخدود",
        "Adds a touch of color to cheeks; build gradually to the desired intensity.",
        "يضيف لمسة لون للخدود مع إمكانية تكثيف اللون تدريجيًا.",
    ),
    "liner": (
        "Makeup",
        "المكياج",
        "Lip Liner",
        "محدد الشفاه",
        "Defines the lip contour and pairs with matching lipstick or gloss.",
        "يحدد محيط الشفاه ويتناسب مع أحمر الشفاه أو الملمع بدرجة ملائمة.",
    ),
    "eyes": (
        "Makeup",
        "المكياج",
        "Eye Makeup",
        "مكياج العيون",
        "Adds definition or color to eye makeup for a customized look.",
        "يمنح مكياج العيون تحديدًا أو لونًا لإطلالة مميزة.",
    ),
    "cleanser": (
        "Skin Care",
        "العناية بالبشرة",
        "Cleansers",
        "غسول البشرة",
        "A facial cleansing step to remove everyday buildup and impurities.",
        "خطوة لتنظيف الوجه من الشوائب والتراكمات اليومية.",
    ),
    "moisturizer": (
        "Skin Care",
        "العناية بالبشرة",
        "Moisturizers",
        "مرطبات البشرة",
        "A moisturizing step for a comfortable daily skin care routine.",
        "خطوة لترطيب البشرة ضمن روتين العناية اليومي.",
    ),
    "serum": (
        "Skin Care",
        "العناية بالبشرة",
        "Serums & Treatments",
        "السيروم والعناية المركزة",
        "A targeted skin care step; use according to the product directions.",
        "خطوة عناية مركزة بالبشرة تُستخدم وفقًا لإرشادات المنتج.",
    ),
    "sun": (
        "Skin Care",
        "العناية بالبشرة",
        "Sun Care",
        "الحماية من الشمس",
        "A daytime skin care step; apply and reapply as directed on the packaging.",
        "خطوة للعناية النهارية بالبشرة؛ يُوضع ويُجدد حسب إرشادات العبوة.",
    ),
    "micellar": (
        "Skin Care",
        "العناية بالبشرة",
        "Makeup Removers & Toners",
        "مزيلات المكياج والتونر",
        "A cleansing or preparation step for a daily facial care routine.",
        "خطوة لتنظيف البشرة أو تجهيزها ضمن روتين العناية اليومي.",
    ),
    "shampoo": (
        "Hair Care",
        "العناية بالشعر",
        "Shampoo",
        "الشامبو",
        "Cleanses hair and scalp as part of a regular hair-washing routine.",
        "ينظف الشعر وفروة الرأس ضمن روتين غسل الشعر المعتاد.",
    ),
    "conditioner": (
        "Hair Care",
        "العناية بالشعر",
        "Conditioners",
        "البلسم",
        "Helps improve hair manageability after shampooing.",
        "يساعد على تسهيل تصفيف الشعر بعد استخدام الشامبو.",
    ),
    "mask": (
        "Hair Care",
        "العناية بالشعر",
        "Hair Masks",
        "ماسكات الشعر",
        "An intensive conditioning step for a weekly hair care routine.",
        "خطوة للعناية المركزة بالشعر ضمن الروتين الأسبوعي.",
    ),
    "hairoil": (
        "Hair Care",
        "العناية بالشعر",
        "Hair Oils & Serums",
        "زيوت وسيروم الشعر",
        "A finishing or conditioning step for smoother-looking hair.",
        "خطوة للعناية بالشعر أو التصفيف للحصول على مظهر أكثر نعومة.",
    ),
    "bodywash": (
        "Bath & Body",
        "العناية بالجسم والاستحمام",
        "Body Wash",
        "غسول الجسم",
        "A daily body cleansing essential for the shower.",
        "منتج أساسي لتنظيف الجسم أثناء الاستحمام اليومي.",
    ),
    "bodylotion": (
        "Bath & Body",
        "العناية بالجسم والاستحمام",
        "Body Lotions & Creams",
        "لوشن وكريمات الجسم",
        "Helps keep body skin feeling moisturized after bathing.",
        "يساعد على الحفاظ على إحساس البشرة بالترطيب بعد الاستحمام.",
    ),
    "deodorant": (
        "Bath & Body",
        "العناية بالجسم والاستحمام",
        "Deodorants",
        "مزيلات العرق",
        "An everyday personal care essential; use as directed.",
        "منتج للعناية الشخصية اليومية يُستخدم وفقًا للإرشادات.",
    ),
    "fragrance": (
        "Fragrance",
        "العطور",
        "Perfumes",
        "عطور",
        "A personal fragrance for everyday wear or special occasions.",
        "عطر شخصي للاستخدام اليومي أو المناسبات الخاصة.",
    ),
}

# Six demo shade choices per makeup family. They are not official shade charts.
SHADES = {
    "lip": [
        ("Rose Nude", "روز نود"),
        ("Soft Mauve", "موف ناعم"),
        ("Peach Beige", "بيج خوخي"),
        ("Classic Red", "أحمر كلاسيكي"),
        ("Berry Wine", "نبيتي توتي"),
        ("Warm Brown", "بني دافئ"),
    ],
    "base": [
        ("Fair Ivory", "عاجي فاتح"),
        ("Light Beige", "بيج فاتح"),
        ("Warm Nude", "نود دافئ"),
        ("Medium Sand", "رملي متوسط"),
        ("Golden Tan", "ذهبي حنطي"),
        ("Deep Cocoa", "كاكاو داكن"),
    ],
    "cheek": [
        ("Soft Pink", "وردي ناعم"),
        ("Peach", "خوخي"),
        ("Dusty Rose", "وردي ترابي"),
        ("Coral", "مرجاني"),
        ("Warm Apricot", "مشمشي دافئ"),
        ("Deep Berry", "توتي داكن"),
    ],
    "eye": [
        ("Black", "أسود"),
        ("Dark Brown", "بني داكن"),
        ("Bronze", "برونزي"),
        ("Taupe", "بني رمادي"),
        ("Plum", "برقوقي"),
        ("Navy", "كحلي"),
    ],
}

# Each entry: category | English range | Arabic range | shade group | EGP base price.
# 10 brands x 5 product families x 6 shade options = 300 records.
MAKEUP = (
    (
        "Maybelline New York",
        "ميبلين نيويورك",
        """
lipstick|Super Stay Matte Ink Liquid Lipstick|سوبر ستاي مات إنك أحمر شفاه سائل|lip|475
gloss|Lifter Gloss|ليفتر ملمع شفاه|lip|420
foundation|Fit Me Matte + Poreless Foundation|فيت مي مات بورلس كريم أساس|base|465
concealer|Instant Age Rewind Concealer|إنستانت إيج ريوايند خافي عيوب|base|490
blush|Fit Me Blush|فيت مي أحمر خدود|cheek|330""",
    ),
    (
        "L'Oreal Paris",
        "لوريال باريس",
        """
lipstick|Color Riche Satin Lipstick|كلر ريتش أحمر شفاه ساتان|lip|490
gloss|Brilliant Signature Lip Gloss|بريليانت سيجنتشر ملمع شفاه|lip|530
foundation|True Match Foundation|ترو ماتش كريم أساس|base|650
concealer|Infallible More Than Concealer|إنفاليبل خافي عيوب|base|540
liner|Color Riche Lip Liner|كلر ريتش محدد شفاه|lip|290""",
    ),
    (
        "NYX Professional Makeup",
        "نيكس بروفيشنال ميك أب",
        """
lipstick|Soft Matte Lip Cream|سوفت مات كريم شفاه|lip|540
gloss|Butter Gloss|باتر جلوس ملمع شفاه|lip|440
foundation|Can\'t Stop Won\'t Stop Foundation|كانت ستوب كريم أساس|base|850
concealer|Bare With Me Concealer Serum|بير ويذ مي سيروم خافي عيوب|base|720
liner|Slim Lip Pencil|سليم قلم تحديد الشفاه|lip|330""",
    ),
    (
        "e.l.f. Cosmetics",
        "إلف كوزمتكس",
        """
lipstick|O Face Satin Lipstick|أو فيس أحمر شفاه ساتان|lip|680
gloss|Glow Reviver Lip Oil|جلو ريفايفر زيت شفاه|lip|620
foundation|Soft Glam Satin Foundation|سوفت جلام كريم أساس ساتان|base|780
concealer|Hydrating Camo Concealer|هايدريتنج كامو خافي عيوب|base|650
blush|Camo Liquid Blush|كامو أحمر خدود سائل|cheek|640""",
    ),
    (
        "essence",
        "إيسنس",
        """
lipstick|Hydra Matte Lipstick|هايدرا مات أحمر شفاه|lip|220
gloss|Extreme Shine Volume Lipgloss|إكستريم شاين ملمع شفاه|lip|190
foundation|Pretty Natural Hydrating Foundation|بريتي ناتشورال كريم أساس مرطب|base|390
blush|The Blush|ذا بلاش أحمر خدود|cheek|230
liner|Soft & Precise Lip Pencil|سوفت آند بريسايس محدد شفاه|lip|115""",
    ),
    (
        "Catrice",
        "كاتريس",
        """
lipstick|Scandalous Matte Lipstick|سكاندالوس أحمر شفاه مطفي|lip|340
gloss|Volumizing Extreme Lip Booster|فوليوميزنج ملمع شفاه|lip|330
foundation|HD Liquid Coverage Foundation|إتش دي ليكويد كريم أساس|base|590
concealer|Liquid Camouflage Concealer|ليكويد كاموفلاج خافي عيوب|base|345
blush|Blush Box|بلاش بوكس أحمر خدود|cheek|310""",
    ),
    (
        "Rimmel London",
        "ريميل لندن",
        """
lipstick|Lasting Finish Lipstick|لاستنج فينيش أحمر شفاه|lip|320
gloss|Oh My Gloss!|أو ماي جلوس ملمع شفاه|lip|300
foundation|Match Perfection Foundation|ماتش بيرفكشن كريم أساس|base|510
concealer|Multi-Tasker Concealer|مالتي تاسكر خافي عيوب|base|390
liner|Lasting Finish Lip Liner|لاستنج فينيش محدد شفاه|lip|195""",
    ),
    (
        "Revlon",
        "ريفلون",
        """
lipstick|Super Lustrous Lipstick|سوبر لاسترس أحمر شفاه|lip|470
gloss|Super Lustrous The Gloss|سوبر لاسترس ملمع شفاه|lip|420
foundation|ColorStay Longwear Foundation|كلر ستاي كريم أساس|base|690
concealer|ColorStay Skin Awaken Concealer|كلر ستاي سكين أويكن خافي عيوب|base|510
eyes|ColorStay Eyeliner|كلر ستاي محدد عيون|eye|385""",
    ),
    (
        "Milani",
        "ميلاني",
        """
lipstick|Color Fetish Matte Lipstick|كلر فيتيش أحمر شفاه مطفي|lip|650
gloss|Keep It Full Lip Plumper|كيب إت فول ملمع شفاه|lip|590
foundation|Conceal + Perfect 2-in-1 Foundation|كونسيل آند بيرفكت كريم أساس|base|820
concealer|Conceal + Perfect Longwear Concealer|كونسيل آند بيرفكت خافي عيوب|base|620
blush|Baked Blush|بيكد بلاش أحمر خدود|cheek|690""",
    ),
    (
        "Wet n Wild",
        "ويت إن وايلد",
        """
lipstick|MegaLast Matte Lip Color|ميجالاست أحمر شفاه مطفي|lip|260
gloss|MegaSlicks Lip Gloss|ميجا سليكز ملمع شفاه|lip|210
foundation|Photo Focus Foundation|فوتو فوكس كريم أساس|base|450
concealer|Incognito Concealer|إنكوجنيتو خافي عيوب|base|310
blush|Color Icon Blush|كلر آيكون أحمر خدود|cheek|290""",
    ),
)

# Each entry: category | EN range | AR range | smaller/larger package | unit | EGP base.
# 10 brands x 10 product families x 2 size options = 200 records.
# Sample package sizes are intended for UI tests, not official brand specifications.
CARE = (
    (
        "CeraVe",
        "سيرافي",
        """
cleanser|Hydrating Cleanser|غسول مرطب|236,473|ml|750
cleanser|Foaming Cleanser|غسول رغوي|236,473|ml|760
cleanser|SA Smoothing Cleanser|غسول إس إيه للتنعيم|236,473|ml|820
cleanser|Hydrating Cream-to-Foam Cleanser|غسول كريمي رغوي مرطب|236,473|ml|790
moisturizer|Moisturising Cream|كريم مرطب|177,454|g|780
moisturizer|Moisturising Lotion|لوشن مرطب|236,473|ml|780
moisturizer|Facial Moisturising Lotion PM|لوشن ترطيب الوجه الليلي|52,89|ml|890
serum|Hydrating Hyaluronic Acid Serum|سيروم حمض الهيالورونيك المرطب|30,50|ml|1050
serum|Resurfacing Retinol Serum|سيروم الريتينول|30,50|ml|1150
sun|Hydrating Mineral Sunscreen SPF 50|واقي شمس معدني مرطب SPF 50|50,75|ml|950""",
    ),
    (
        "La Roche-Posay",
        "لاروش بوزيه",
        """
cleanser|Effaclar Purifying Foaming Gel|إيفاكلار جل منظف رغوي|200,400|ml|850
cleanser|Toleriane Dermo-Cleanser|توليريان منظف للبشرة|200,400|ml|890
moisturizer|Cicaplast Baume B5+|سيكابلاست بلسم بي 5 بلس|40,100|ml|710
moisturizer|Toleriane Sensitive Cream|توليريان كريم مرطب للبشرة الحساسة|40,80|ml|850
bodylotion|Lipikar Baume AP+M|ليبيكار بلسم للجسم|200,400|ml|990
bodywash|Lipikar Syndet AP+|ليبيكار كريم منظف للجسم|200,400|ml|790
serum|Hyalu B5 Serum|هيالو بي 5 سيروم|30,50|ml|1550
serum|Effaclar Ultra Concentrated Serum|إيفاكلار سيروم مركز|30,50|ml|1490
sun|Anthelios UVMune 400 Invisible Fluid SPF 50+|أنثيليوس يو في ميون فلويد SPF 50+|50,75|ml|1050
micellar|Micellar Water Ultra|ماء ميسيلار ألترا|200,400|ml|680""",
    ),
    (
        "Bioderma",
        "بيوديرما",
        """
micellar|Sensibio H2O Micellar Water|سينسيبيو إتش 2 أو ماء ميسيلار|250,500|ml|630
micellar|Sebium H2O Micellar Water|سيبيوم إتش 2 أو ماء ميسيلار|250,500|ml|620
micellar|Hydrabio H2O Micellar Water|هيدرابيو إتش 2 أو ماء ميسيلار|250,500|ml|650
cleanser|Sebium Gel Moussant|سيبيوم جل رغوي|200,500|ml|740
cleanser|Sensibio Gel Moussant|سينسيبيو جل رغوي|200,500|ml|750
bodywash|Atoderm Shower Oil|أتوديرم زيت الاستحمام|200,1000|ml|660
bodylotion|Atoderm Intensive Baume|أتوديرم بلسم مكثف|200,500|ml|950
moisturizer|Hydrabio Gel-Creme|هيدرابيو جل كريم|40,80|ml|890
sun|Photoderm Aquafluide SPF 50+|فوتوديرم أكوافلويد SPF 50+|40,80|ml|940
moisturizer|Sebium Hydra|سيبيوم هيدرا مرطب|40,80|ml|750""",
    ),
    (
        "Garnier",
        "غارنييه",
        """
micellar|Micellar Cleansing Water All-in-1|ماء ميسيلار للتنظيف الكل في واحد|100,400|ml|140
micellar|Micellar Oil-Infused Cleansing Water|ماء ميسيلار بالزيت|100,400|ml|165
serum|Vitamin C Brightening Serum|سيروم فيتامين سي للإشراق|15,30|ml|270
cleanser|Pure Active Charcoal Face Wash|بيور أكتيف غسول بالفحم|100,150|ml|165
sun|Ambre Solaire Super UV Fluid SPF 50+|أمبر سولير سوبر يو في فلويد SPF 50+|40,75|ml|520
shampoo|Fructis Aloe Hydra Bomb Shampoo|فروكتيس شامبو الألوفيرا|250,400|ml|185
shampoo|Fructis Goodbye Damage Shampoo|فروكتيس شامبو جودباي دامج|250,400|ml|190
conditioner|Ultra Doux Avocado & Shea Conditioner|ألترا دو بلسم الأفوكادو والشيا|200,400|ml|180
mask|Hair Food Banana Mask|هير فود ماسك الموز|390,500|ml|420
mask|Hair Food Papaya Mask|هير فود ماسك البابايا|390,500|ml|425""",
    ),
    (
        "NIVEA",
        "نيفيا",
        """
moisturizer|NIVEA Soft Moisturising Cream|سوفت كريم مرطب|100,200|ml|165
moisturizer|NIVEA Creme|كريم نيفيا|75,150|ml|110
bodylotion|Rich Nourishing Body Lotion|لوشن الجسم المغذي|250,400|ml|185
bodylotion|Aloe & Hydration Body Lotion|لوشن الجسم بالصبار|250,400|ml|180
bodywash|Creme Soft Shower Gel|كريم سوفت جل استحمام|250,500|ml|150
bodywash|Fresh Pure Shower Gel|فريش بيور جل استحمام|250,500|ml|150
deodorant|Pearl & Beauty Deodorant Roll-On|بيرل آند بيوتي مزيل عرق رول|25,50|ml|85
deodorant|Black & White Invisible Spray|بلاك آند وايت بخاخ مزيل عرق|150,200|ml|170
sun|Sun Protect & Moisture SPF 50+|صن بروتكت آند مويستشر SPF 50+|100,200|ml|430
micellar|MicellAIR Micellar Water|ميسيل إير ماء ميسيلار|200,400|ml|160""",
    ),
    (
        "Dove",
        "دوف",
        """
bodywash|Deeply Nourishing Body Wash|غسول جسم ديبلي نوريشينج|250,500|ml|175
bodywash|Sensitive Skin Body Wash|غسول الجسم للبشرة الحساسة|250,500|ml|180
bodywash|Shea Butter & Vanilla Body Wash|غسول جسم بزبدة الشيا والفانيليا|250,500|ml|190
bodylotion|Intensive Care Body Lotion|لوشن جسم إنتنسيف كير|250,400|ml|200
bodylotion|Restoring Ritual Body Lotion|لوشن جسم ريستورينج ريتشوال|250,400|ml|210
deodorant|Original Antiperspirant Roll-On|أوريجينال مزيل عرق رول|25,50|ml|90
deodorant|Go Fresh Cucumber Spray|جو فريش بخاخ بالخيار|150,200|ml|165
shampoo|Intensive Repair Shampoo|إنتنسيف ريبير شامبو|200,400|ml|160
conditioner|Intensive Repair Conditioner|إنتنسيف ريبير بلسم|180,350|ml|155
mask|Nourishing Secrets Hair Mask|نوريشينج سيكريتس ماسك الشعر|200,400|ml|260""",
    ),
    (
        "The Ordinary",
        "ذا أورديناري",
        """
serum|Niacinamide 10% + Zinc 1%|نياسيناميد 10% وزنك 1%|30,60|ml|680
serum|Hyaluronic Acid 2% + B5|حمض الهيالورونيك 2% وبي 5|30,60|ml|750
serum|Caffeine Solution 5% + EGCG|محلول الكافيين 5%|15,30|ml|480
serum|Alpha Arbutin 2% + HA|ألفا أربوتين 2% وهيالورونيك|30,60|ml|870
serum|Squalane 100% Plant-Derived|سكوالان نباتي 100%|30,60|ml|690
micellar|Glycolic Acid 7% Exfoliating Toner|تونر حمض الجليكوليك 7%|100,240|ml|780
cleanser|Squalane Cleanser|غسول السكوالان|50,150|ml|640
cleanser|Glucoside Foaming Cleanser|غسول جلوكوسايد رغوي|50,150|ml|670
moisturizer|Natural Moisturizing Factors + HA|مرطب ناتشورال مويستشرايزنج فاكتورز|30,100|ml|510
serum|Multi-Peptide + HA Serum|سيروم متعدد الببتيدات وهيالورونيك|30,60|ml|1150""",
    ),
    (
        "L'Oreal Elvive",
        "لوريال إلفيف",
        """
shampoo|Dream Lengths Shampoo|دريم لينثس شامبو|200,400|ml|195
conditioner|Dream Lengths Conditioner|دريم لينثس بلسم|200,400|ml|185
mask|Dream Lengths Hair Mask|دريم لينثس ماسك الشعر|200,300|ml|310
shampoo|Hyaluron Moisture Shampoo|هيالورون مويستشر شامبو|200,400|ml|210
conditioner|Hyaluron Moisture Conditioner|هيالورون مويستشر بلسم|200,400|ml|200
shampoo|Total Repair 5 Shampoo|توتال ريبير 5 شامبو|200,400|ml|190
conditioner|Total Repair 5 Conditioner|توتال ريبير 5 بلسم|200,400|ml|180
mask|Total Repair 5 Mask|توتال ريبير 5 ماسك الشعر|200,300|ml|290
hairoil|Extraordinary Oil Hair Serum|إكسترا أورديناري أويل سيروم الشعر|50,100|ml|390
shampoo|Color Protect Shampoo|كلر بروتكت شامبو|200,400|ml|190""",
    ),
    (
        "OGX",
        "أو جي إكس",
        """
shampoo|Renewing Argan Oil of Morocco Shampoo|شامبو زيت الأرجان المغربي|385,577|ml|520
conditioner|Renewing Argan Oil of Morocco Conditioner|بلسم زيت الأرجان المغربي|385,577|ml|520
shampoo|Nourishing Coconut Milk Shampoo|شامبو حليب جوز الهند|385,577|ml|490
conditioner|Nourishing Coconut Milk Conditioner|بلسم حليب جوز الهند|385,577|ml|490
shampoo|Biotin & Collagen Shampoo|شامبو البيوتين والكولاجين|385,577|ml|530
conditioner|Biotin & Collagen Conditioner|بلسم البيوتين والكولاجين|385,577|ml|530
shampoo|Brazilian Keratin Smooth Shampoo|شامبو الكيراتين البرازيلي|385,577|ml|540
conditioner|Brazilian Keratin Smooth Conditioner|بلسم الكيراتين البرازيلي|385,577|ml|540
hairoil|Argan Oil of Morocco Penetrating Oil|زيت الأرجان المغربي للشعر|50,100|ml|490
hairoil|Coconut Miracle Oil|زيت جوز الهند ميراكل|50,100|ml|475""",
    ),
    (
        "Lattafa",
        "لطافة",
        """
fragrance|Khamrah Eau de Parfum|خمرة أو دو بارفان|50,100|ml|1350
fragrance|Khamrah Qahwa Eau de Parfum|خمرة قهوة أو دو بارفان|50,100|ml|1450
fragrance|Yara Eau de Parfum|يارا أو دو بارفان|50,100|ml|1150
fragrance|Yara Tous Eau de Parfum|يارا توس أو دو بارفان|50,100|ml|1180
fragrance|Asad Eau de Parfum|أسد أو دو بارفان|50,100|ml|1250
fragrance|Fakhar Black Eau de Parfum|فخر الأسود أو دو بارفان|50,100|ml|1200
fragrance|Ana Abiyedh Eau de Parfum|أنا الأبيض أو دو بارفان|50,100|ml|900
fragrance|Bade'e Al Oud Oud for Glory Eau de Parfum|بديع العود عود فور جلوري أو دو بارفان|50,100|ml|1400
fragrance|Ameer Al Oudh Intense Oud Eau de Parfum|أمير العود إنتنس أو دو بارفان|50,100|ml|1050
fragrance|Mayar Eau de Parfum|ميار أو دو بارفان|50,100|ml|1150""",
    ),
)

ADS = (
    (
        "Everyday Skin Care",
        "العناية اليومية بالبشرة",
        "Explore cleansers, moisturizers and serums for your routine.",
        "اكتشفي الغسول والمرطبات والسيروم لروتينك اليومي.",
    ),
    (
        "Makeup Edit",
        "مختارات المكياج",
        "Find lip colors, foundations and blush in different shades.",
        "اختاري من درجات أحمر الشفاه وكريم الأساس وأحمر الخدود.",
    ),
    (
        "Hair Care Essentials",
        "أساسيات العناية بالشعر",
        "Explore shampoos, conditioners, masks and hair oils.",
        "اكتشفي الشامبو والبلسم والماسكات وزيوت الشعر.",
    ),
    (
        "Bath & Body Favorites",
        "مختارات العناية بالجسم",
        "Personal care essentials for your everyday routine.",
        "أساسيات العناية الشخصية لروتينك اليومي.",
    ),
    (
        "Fragrance Collection",
        "مجموعة العطور",
        "Find a fragrance for everyday wear or special occasions.",
        "اختاري عطرك للاستخدام اليومي أو المناسبات الخاصة.",
    ),
)


CatalogRow = dict[str, Any]


def stable_key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16].upper()


def catalog_rows() -> list[CatalogRow]:
    rows: list[CatalogRow] = []
    for brand, brand_ar, data in MAKEUP:
        for line in data.strip().splitlines():
            category, name, name_ar, group, base = line.split("|")
            for index, (option, option_ar) in enumerate(SHADES[group]):
                rows.append(
                    dict(
                        brand=brand,
                        brand_ar=brand_ar,
                        category=category,
                        name=name,
                        name_ar=name_ar,
                        option=option,
                        option_ar=option_ar,
                        base=int(base),
                        factor=Decimal("1"),
                        shade_index=index,
                    )
                )
    for brand, brand_ar, data in CARE:
        for line in data.strip().splitlines():
            category, name, name_ar, sizes, unit, base = line.split("|")
            small, large = map(int, sizes.split(","))
            for amount in (small, large):
                # Larger packs have lower simulated cost per unit.
                factor = (
                    Decimal("1")
                    if amount == small
                    else min(
                        Decimal("2.8"),
                        Decimal("1")
                        + (Decimal(amount) / Decimal(small) - 1) * Decimal("0.64"),
                    )
                )
                rows.append(
                    dict(
                        brand=brand,
                        brand_ar=brand_ar,
                        category=category,
                        name=name,
                        name_ar=name_ar,
                        option=f"{amount} {unit}",
                        option_ar=f'{amount} {"مل" if unit == "ml" else "جم"}',
                        base=int(base),
                        factor=factor,
                        shade_index=None,
                    )
                )
    for row in rows:
        row["sku"] = "WASLA-DEMO-" + stable_key(
            row["brand"], row["name"], row["option"]
        )
        row["title_en"] = f"{row['brand']} {row['name']} - {row['option']}"
        row["title_ar"] = f"{row['brand_ar']} {row['name_ar']} - {row['option_ar']}"
    assert (
        len(rows)
        == len({r["sku"] for r in rows})
        == len({r["title_en"] for r in rows})
        == 500
    )
    return rows


def price_and_stock(row: CatalogRow) -> dict[str, Any]:
    rng = random.Random(row["sku"])
    reference = (Decimal(row["base"]) * row["factor"]).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    discount = rng.choice([0, 0, 0, 0, 5, 10, 15, 20, 25, 30])
    price = (reference * Decimal(100 - discount) / 100).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return {
        "default_price": price,
        "compare_at_price": reference if discount else None,
        "stock_quantity": (
            0
            if rng.random() < 0.06
            else rng.randint(1, 7) if rng.random() < 0.15 else rng.randint(8, 180)
        ),
        "is_newest": rng.random() < 0.18,
        "is_best_seller": rng.random() < 0.15,
        "is_featured": rng.random() < 0.12,
    }


def mock_image(
    path: str,
    heading: str,
    label: str,
    option: str = "",
    category: str = "brand",
    shade_index: int | None = None,
    alternate: bool = False,
) -> str:
    """Offline illustrative artwork; no network or official product photography."""
    if default_storage.exists(path):
        return path
    from PIL import Image, ImageDraw, ImageFont

    rng = random.Random(path)
    palettes = [
        (219, 166, 157),
        (172, 196, 182),
        (185, 176, 211),
        (233, 205, 163),
        (153, 187, 210),
        (208, 172, 188),
    ]
    accent = (
        palettes[shade_index % len(palettes)]
        if shade_index is not None
        else rng.choice(palettes)
    )

    # Pillow includes DejaVu or its own scalable fallback in supported versions.
    def font(
        size: int, bold: bool = False
    ) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        try:
            return ImageFont.truetype(
                "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size
            )
        except OSError:
            return ImageFont.load_default(size=size)

    wide = category == "ad"
    w, h = (960, 420) if wide else (640, 640)
    image = Image.new("RGB", (w, h), (250, 248, 245))
    draw = ImageDraw.Draw(image)
    ink = (42, 38, 38)
    draw.ellipse(
        (w * 0.53, -h * 0.15, w * 1.15, h * 0.85),
        fill=tuple((x + 255) // 2 for x in accent),
    )
    draw.ellipse(
        (-w * 0.22, h * 0.6, w * 0.35, h * 1.2),
        fill=tuple((x + 255) // 2 for x in accent),
    )
    if category in CATEGORIES and not alternate:
        # Simple pack silhouettes: bottle/tube/jar/compact/lipstick.
        draw.ellipse((165, 510, 475, 553), fill=(224, 220, 216))
        if category in {"lipstick", "liner", "eyes", "gloss"}:
            draw.rounded_rectangle(
                (267, 120, 373, 490), radius=22, fill=accent, outline=ink, width=2
            )
            draw.rounded_rectangle((267, 120, 373, 218), radius=15, fill=ink)
            draw.rounded_rectangle((277, 270, 363, 430), radius=8, fill=(250, 248, 245))
        elif category in {"blush", "mask", "moisturizer"}:
            draw.rounded_rectangle(
                (170, 240, 470, 502), radius=50, fill=accent, outline=ink, width=2
            )
            draw.rounded_rectangle((170, 240, 470, 300), radius=15, fill=ink)
        elif category == "fragrance":
            draw.rounded_rectangle(
                (208, 205, 432, 510), radius=38, fill=accent, outline=ink, width=2
            )
            draw.rounded_rectangle((278, 112, 362, 222), radius=12, fill=ink)
        else:
            draw.rounded_rectangle(
                (225, 172, 415, 515), radius=34, fill=accent, outline=ink, width=2
            )
            draw.rounded_rectangle((269, 105, 371, 185), radius=12, fill=ink)
        draw.rounded_rectangle((237, 320, 403, 412), radius=8, fill=(250, 248, 245))
        draw.text((320, 347), "WASLA", anchor="mm", fill=ink, font=font(21, True))
        draw.text((320, 381), "DEMO", anchor="mm", fill=ink, font=font(16))
        draw.text((320, 36), heading, anchor="mt", fill=ink, font=font(25, True))
        lines = textwrap.wrap(label, width=42)[:2]
        for j, line in enumerate(lines):
            draw.text(
                (320, 555 + j * 25), line, anchor="mt", fill=ink, font=font(19, True)
            )
        draw.text((320, 617), option, anchor="ms", fill=ink, font=font(19))
    else:
        draw.rounded_rectangle(
            (w * 0.12, h * 0.12, w * 0.88, h * 0.88), radius=30, fill=(255, 255, 255)
        )
        draw.text(
            (w / 2, h * 0.26),
            heading,
            anchor="mm",
            fill=ink,
            font=font(32 if wide else 28, True),
        )
        for j, line in enumerate(
            textwrap.wrap(label, width=38 if not wide else 52)[:4]
        ):
            draw.text(
                (w / 2, h * 0.42 + j * 29), line, anchor="mm", fill=ink, font=font(22)
            )
        draw.text((w / 2, h * 0.74), option, anchor="mm", fill=ink, font=font(21))
        draw.text(
            (w / 2, h * 0.83),
            "WASLA DEMO ARTWORK",
            anchor="mm",
            fill=ink,
            font=font(15, True),
        )
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=85, optimize=True)
    return default_storage.save(path, ContentFile(buffer.getvalue()))


class Command(BaseCommand):
    help = (
        "Seed 500 bilingual Wasla demo products, categories, brands, stores, "
        "ads, demo users and reviews."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--password",
            default="WaslaDemo123!",
            help="Password assigned to the seeded demo accounts.",
        )
        parser.add_argument(
            "--no-images",
            action="store_true",
            help="Use existing default.jpeg instead of generating demo packshots.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        environment = os.environ.get("ENV", "local").strip().lower()
        if environment not in {"local", "dev", "development"}:
            raise CommandError(
                "seed_catalog is allowed only in local or development environments."
            )
        password = options["password"]
        if not password:
            raise CommandError("The seed account password cannot be empty.")
        rows = catalog_rows()
        self.no_images = options["no_images"]
        self.created = 0
        self.existing = 0
        self.brands: dict[str, Brand] = {}
        self.stores: dict[str, Store] = {}
        self.categories: dict[tuple[int, int | None, str], Category] = {}
        self.products: list[tuple[Product, CatalogRow]] = []
        with translation.override("en"), transaction.atomic():
            users = self.seed_users(password)
            self.seed_guest_user()
            for row in rows:
                self.seed_product(row)
            self.link_variants()
            for title, title_ar, subtitle, subtitle_ar in ADS:
                self.seed_ad(title, title_ar, subtitle, subtitle_ar)
            review_count = self.seed_reviews(
                [users["+201000000002"], users["+201000000003"]]
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Catalog ready: {len(rows)} demo products ({self.created} created, {self.existing} existing), "
                f"{len(self.brands)} brands, {len(self.stores)} stores, "
                f"{len(self.categories)} category nodes, "
                f"{len(ADS)} demo ads, {len(users)} users, 1 guest, {review_count} new demo reviews."
            )
        )
        self.stdout.write("Admin phone: +201000000001")
        self.stdout.write("Customer phones: +201000000002, +201000000003")

    @staticmethod
    def seed_users(password: str) -> dict[str, User]:
        user_model = get_user_model()
        user_data = (
            {
                "phone": "+201000000001",
                "email": "admin@wasla.local",
                "full_name": "Wasla Admin",
                "is_staff": True,
                "is_superuser": True,
            },
            {
                "phone": "+201000000002",
                "email": "nour@wasla.local",
                "full_name": "Nour Hassan",
                "is_staff": False,
                "is_superuser": False,
            },
            {
                "phone": "+201000000003",
                "email": "salma@wasla.local",
                "full_name": "Salma Ahmed",
                "is_staff": False,
                "is_superuser": False,
            },
        )
        users: dict[str, User] = {}
        for values in user_data:
            phone = str(values["phone"])
            defaults = {**values, "is_active": True}
            defaults.pop("phone")
            user, _ = user_model.objects.update_or_create(
                phone=phone,
                defaults=defaults,
            )
            user.set_password(password)
            user.save(update_fields=["password"])
            users[phone] = user
        return users

    @staticmethod
    def seed_guest_user() -> None:
        GuestUser.objects.update_or_create(
            session_key="seed-guest-session",
            defaults={"expires_at": guest_user_expiration()},
        )

    def image(
        self,
        key: str,
        title: str,
        label: str,
        option: str = "",
        category: str = "brand",
        shade_index: int | None = None,
        alternate: bool = False,
    ) -> str:
        if self.no_images:
            return "default.jpeg"
        filename = stable_key(key, "detail" if alternate else "primary").lower()
        return mock_image(
            f"wasla_demo/{category}/{filename}.jpg",
            title,
            label,
            option,
            category,
            shade_index,
            alternate,
        )

    @staticmethod
    def ensure_visible(obj: Brand | Store | Category) -> None:
        if not obj.is_published_at():
            raise CommandError(
                f"{type(obj).__name__} {obj.pk} already exists but is not published; it was not modified."
            )

    def owner(self, row: CatalogRow) -> Store:
        brand_name = row["brand"]
        if brand_name not in self.brands:
            brand = Brand.objects.filter(title_en=brand_name).first()
            if brand is None:
                brand = Brand.objects.create(
                    title=brand_name,
                    title_en=brand_name,
                    title_ar=row["brand_ar"],
                    image=self.image(
                        "brand:" + brand_name, brand_name, "Beauty collection"
                    ),
                    is_published=True,
                )
            self.ensure_visible(brand)
            self.brands[brand_name] = brand
        if "Online Store" not in self.stores:
            store = Store.objects.filter(title_en="Online Store").first()
            if store is None:
                store = Store.objects.create(
                    title="Online Store",
                    title_en="Online Store",
                    title_ar="المتجر الإلكتروني",
                    image=self.image(
                        "store:Online Store",
                        "Wasla",
                        "Online Store",
                        category="store",
                    ),
                    is_published=True,
                )
            self.ensure_visible(store)
            self.stores["Online Store"] = store
        return self.stores["Online Store"]

    def get_category(
        self,
        store: Store,
        title: str,
        title_ar: str,
        parent: Category | None = None,
    ) -> Category:
        key = (store.pk, parent.pk if parent else None, title)
        if key not in self.categories:
            category = Category.objects.filter(
                stores=store, parent=parent, title_en=title
            ).first()
            if category is None:
                if parent is not None:
                    parent.refresh_from_db()
                category = Category.objects.create(
                    parent=parent,
                    title=title,
                    title_en=title,
                    title_ar=title_ar,
                    image=self.image(
                        f"category:{store.pk}:{title}",
                        title,
                        "Beauty collection",
                        category="category",
                    ),
                    is_published=True,
                )
                category.stores.add(store)
            self.ensure_visible(category)
            self.categories[key] = category
        return self.categories[key]

    def seed_product(self, row: CatalogRow) -> None:
        store = self.owner(row)
        brand = self.brands[row["brand"]]
        root_en, root_ar, leaf_en, leaf_ar, detail_en, detail_ar = CATEGORIES[
            row["category"]
        ]
        root = self.get_category(store, root_en, root_ar)
        category = self.get_category(store, leaf_en, leaf_ar, root)
        product = Product.objects.filter(sku=row["sku"]).first()
        if product is not None:
            if (
                product.title_en != row["title_en"]  # type: ignore[attr-defined]
                or product.brand_id != brand.pk
            ):
                raise CommandError(
                    f'Demo SKU collision: {row["sku"]}. Existing product was not overwritten.'
                )
            self.existing += 1
        else:
            choice_en = "Shade" if row["shade_index"] is not None else "Pack size"
            choice_ar = "الدرجة" if row["shade_index"] is not None else "حجم العبوة"
            description_en = f"{row['name']} by {row['brand']}. {detail_en}\n{choice_en}: {row['option']}."
            description_ar = f"{row['name_ar']} من {row['brand_ar']}. {detail_ar}\n{choice_ar}: {row['option_ar']}."
            product = Product(
                category=category,
                brand=brand,
                sku=row["sku"],
                barcode=None,
                variant_label=row["option"],
                title=row["title_en"],
                title_en=row["title_en"],
                title_ar=row["title_ar"],
                description=description_en,
                description_en=description_en,
                description_ar=description_ar,
                image=self.image(
                    row["sku"],
                    row["brand"],
                    row["name"],
                    row["option"],
                    row["category"],
                    row["shade_index"],
                ),
                is_published=True,
                **price_and_stock(row),
            )
            product.full_clean()
            product.save()
            self.created += 1
            # Add a distinct detail artwork for gallery and product-detail testing.
            detail = self.image(
                row["sku"],
                row["brand"],
                row["name"],
                row["option"],
                row["category"],
                row["shade_index"],
                alternate=True,
            )
            ProductImage.objects.create(product=product, image=detail)
        self.products.append((product, row))

    def link_variants(self) -> None:
        families: dict[tuple[int, str, str], list[Product]] = {}
        for product, row in self.products:
            if not product.variant_label:
                continue
            key = (product.brand_id, row["name"], row["category"])
            families.setdefault(key, []).append(product)
        for family in families.values():
            if len(family) < 2:
                continue
            parent = family[0]
            if parent.variant_parent_id:
                parent.variant_parent = None
                parent.save(update_fields=["variant_parent", "updated_at"])
            for variant in family[1:]:
                if variant.variant_parent_id != parent.pk:
                    variant.variant_parent = parent
                    variant.save(update_fields=["variant_parent", "updated_at"])

    def seed_ad(
        self, title: str, title_ar: str, subtitle: str, subtitle_ar: str
    ) -> None:
        # Explicit demo identifier in the title avoids taking over existing campaigns.
        title = "Demo: " + title
        title_ar = "تجريبي: " + title_ar
        if not Ad.objects.filter(title_en=title).exists():
            Ad.objects.create(
                title=title,
                title_en=title,
                title_ar=title_ar,
                subtitle=subtitle,
                subtitle_en=subtitle,
                subtitle_ar=subtitle_ar,
                image=self.image("ad:" + title, title, subtitle, category="ad"),
                is_published=True,
            )

    def seed_reviews(self, reviewers: list[Any]) -> int:
        templates = {
            5: (
                "Demo review: The packaging was neat and the product was easy to use.",
                "تقييم تجريبي: التغليف مرتب والمنتج سهل الاستخدام.",
            ),
            4: (
                "Demo review: Good overall experience, would consider buying again.",
                "تقييم تجريبي: تجربة جيدة بشكل عام وقد أشتريه مرة أخرى.",
            ),
            3: (
                "Demo review: The product was acceptable but not my first choice.",
                "تقييم تجريبي: المنتج مقبول لكنه ليس اختياري الأول.",
            ),
            2: (
                "Demo review: The product did not suit my personal preferences.",
                "تقييم تجريبي: المنتج لم يناسب تفضيلاتي الشخصية.",
            ),
            1: (
                "Demo review: Not the right choice for me.",
                "تقييم تجريبي: لم يكن الاختيار المناسب لي.",
            ),
        }
        count = 0
        for product, row in self.products:
            rng = random.Random(row["sku"] + ":reviews")
            for reviewer in reviewers:
                if rng.random() < 0.55:
                    rating = rng.choice([1, 2, 3, 4, 4, 4, 5, 5, 5, 5])
                    en, ar = templates[rating]
                    _, created = ProductReview.objects.get_or_create(
                        product=product,
                        user=reviewer,
                        defaults={
                            "rating": rating,
                            "description": ar if reviewer == reviewers[0] else en,
                        },
                    )
                    count += int(created)
        return count
