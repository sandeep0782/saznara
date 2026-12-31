import time
from datetime import timedelta
from io import BytesIO

import barcode
from barcode.writer import ImageWriter
from django.core.files import File
from django.db import models
from django.utils import timezone

# Create your models here.
from accounts.models import Profile


class Brand(models.Model):
    vendor = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="brands",
    )
    name = models.CharField(max_length=100, unique=True, null=True, blank=True)
    abb = models.CharField(
        max_length=2,
        unique=True,
    )
    snapdeal_brand_id = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        unique=True,
    )
    meesho_service_id = models.CharField(max_length=30, null=True, blank=True)

    def __str__(self):
        return self.name


class Article_Type(models.Model):
    name = models.CharField(max_length=100, unique=True, null=True, blank=True)
    abb = models.CharField(max_length=2, unique=True, null=True, blank=True)

    def __str__(self):
        return self.name


class Unit(models.Model):
    name = models.CharField(max_length=100, unique=True, null=True, blank=True)
    short_name = models.CharField(max_length=100, null=True, blank=True)

    def __str__(self):
        return self.name


class Gender(models.Model):
    name = models.CharField(max_length=100, unique=True, null=True, blank=True)
    abb = models.CharField(max_length=1, null=True, blank=True)

    def save(self, *args, **kwargs):
        if self.name and len(self.name) >= 3:
            self.abb = self.name[0]  # 2nd and 4th characters (index 1 and 3)
        else:
            self.abb = None  # Or handle it as you need
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Size(models.Model):
    size = models.CharField(max_length=9, unique=True, null=True, blank=True)
    abb = models.CharField(max_length=100, null=True, blank=True)
    remarks = models.CharField(max_length=100, null=True, blank=True)

    def __str__(self):
        return str(self.size)


class Color(models.Model):
    color = models.CharField(max_length=100, unique=True, null=True, blank=True)
    abb = models.CharField(max_length=3, null=True, blank=True)

    def __str__(self):
        return str(self.color)


DESIGN_PATTERN_CHOICES = [
    ("APPLIQUE", "Applique"),
    ("CHECKED", "Checked"),
    ("CHIKANKARI", "Chikankari"),
    ("COLORBLOCKED", "Colorblocked"),
    ("DIGITAL_PRINT", "Digital Print"),
    ("DYED_WASHED", "Dyed/ Washed"),
    ("EMBELLISHED", "Embellished"),
    ("EMBROIDERED", "Embroidered"),
    ("PRINTED", "Printed"),
    ("SELF_DESIGN", "Self-Design"),
    ("SOLID", "Solid"),
    ("STRIPED", "Striped"),
    ("WOVEN_DESIGN", "Woven Design"),
    ("ZARI_EMBROIDERED", "Zari Embroidered"),
    ("ZARI_WOVEN", "Zari Woven"),
]

PALLU_DETAILS_CHOICES = [
    ("colourblock", "Colourblock"),
    ("embellished", "Embellished"),
    ("embroidered", "Embroidered"),
    ("half_half", "Half & Half"),
    ("jacquard", "Jacquard"),
    ("printed", "Printed"),
    ("same_as_border", "Same as Border"),
    ("same_as_saree", "Same as Saree"),
    ("solid", "Solid"),
    ("woven_design", "Woven Design"),
    ("zari_woven", "Zari Woven"),
]

ORNAMENTATION_CHOICES = [
    ("aari_work", "Aari Work"),
    ("applique", "Applique"),
    ("beads_stones", "Beads & Stones"),
    ("brocade", "Brocade"),
    ("brooch", "Brooch"),
    ("cutwork", "Cutwork"),
    ("embroidered", "Embroidered"),
    ("frills", "Frills"),
    ("gota_work", "Gota Work"),
    ("jacquard", "Jacquard"),
    ("kundan", "Kundan"),
    ("lace_border", "Lace Border"),
    ("maggam_work", "Maggam Work"),
    ("mirror_work", "Mirror Work"),
    ("mukaish", "Mukaish"),
    ("not_applicable", "Not Applicable"),
    ("patchwork", "Patchwork"),
    ("pintucks", "Pintucks"),
    ("pom_pom", "Pom-Pom"),
    ("ruffle", "Ruffle"),
    ("sequinned", "Sequinned"),
    ("tassels_latkans", "Tassels and Latkans"),
    ("zardozi", "Zardozi"),
]

OCCASION_CHOICES = [
    ("bridal_saree", "Bridal Saree"),
    ("celebrity_inspired", "Celebrity Inspired"),
    ("daily", "Daily"),
    ("farewell", "Farewell"),
    ("party", "Party"),
    ("traditional", "Traditional"),
    ("wedding", "Wedding"),
    ("party_and_festive", "Party & Festive"),
]

LOOM_TYPE_CHOICES = [
    ("handloom", "Handloom"),
    ("powerloom", "Powerloom"),
]

BORDER_WIDTH_CHOICES = [
    ("big_border", "Big Border"),
    ("no", "No"),
    ("no_border", "No Border"),
    ("small_border", "Small Border"),
]

BLOUSE_PATTERN_CHOICES = [
    ("embellished", "Embellished"),
    ("embroidered", "Embroidered"),
    ("foil_printed", "Foil Printed"),
    ("jacquard", "Jacquard"),
    ("printed", "Printed"),
    ("same_as_border", "Same as Border"),
    ("same_as_pallu", "Same as Pallu"),
    ("same_as_saree", "Same as Saree"),
    ("sequence", "Sequence"),
    ("sequinned", "Sequinned"),
    ("solid", "Solid"),
    ("woven_design", "Woven Design"),
    ("zari_woven", "Zari Woven"),
]

BLOUSE_FABRIC_CHOICES = [
    ("acrylic", "Acrylic"),
    ("art_silk", "Art Silk"),
    ("bamboo", "Bamboo"),
    ("banarasi_silk", "Banarasi Silk"),
    ("bangalori_silk", "Bangalori Silk"),
    ("brocade", "Brocade"),
    ("chambray", "Chambray"),
    ("chanderi_cotton", "Chanderi Cotton"),
    ("chanderi_silk", "Chanderi Silk"),
    ("chiffon", "Chiffon"),
    ("cotton", "Cotton"),
    ("cotton_blend", "Cotton Blend"),
    ("cotton_cambric", "Cotton Cambric"),
    ("cotton_linen", "Cotton Linen"),
    ("cotton_silk", "Cotton Silk"),
    ("cotton_slub", "Cotton Slub"),
    ("crepe", "Crepe"),
    ("denim", "Denim"),
    ("dola_silk", "Dola Silk"),
    ("dupion_silk", "Dupion Silk"),
    ("eri_silk", "Eri Silk"),
    ("georgette", "Georgette"),
    ("italian_silk", "Italian Silk"),
    ("jacquard", "Jacquard"),
    ("jute_cotton", "Jute Cotton"),
    ("jute_khadi", "Jute Khadi"),
    ("jute_silk", "Jute Silk"),
    ("kanjeevaram_silk", "Kanjeevaram Silk"),
    ("khadi_cotton", "Khadi Cotton"),
    ("khadi_silk", "Khadi Silk"),
    ("khan", "Khan"),
    ("kora_muslin", "Kora Muslin"),
    ("kota_doria_cotton", "Kota Doria Cotton"),
    ("kota_doria_silk", "Kota Doria Silk"),
    ("lace", "Lace"),
    ("linen", "Linen"),
    ("linen_blend", "Linen Blend"),
    ("litchi_silk", "Litchi Silk"),
    ("lycra", "Lycra"),
    ("lycra_blend", "Lycra Blend"),
    ("malai_silk", "Malai Silk"),
    ("muga_silk", "Muga Silk"),
    ("mulberry_silk", "Mulberry Silk"),
    ("mulmul", "Mulmul"),
    ("muslin", "Muslin"),
    ("mysore_silk", "Mysore Silk"),
    ("net", "Net"),
    ("no_blouse", "No Blouse"),
    ("nylon", "Nylon"),
    ("organza", "Organza"),
    ("paper_silk", "Paper Silk"),
    ("pashmina", "Pashmina"),
    ("poly_blend", "Poly Blend"),
    ("poly_chiffon", "Poly Chiffon"),
    ("poly_crepe", "Poly Crepe"),
    ("poly_georgette", "Poly Georgette"),
    ("poly_silk", "Poly Silk"),
    ("polycotton", "Polycotton"),
    ("polyester", "Polyester"),
    ("rayon", "Rayon"),
    ("rayon_slub", "Rayon Slub"),
    ("sana_silk", "Sana Silk"),
    ("satin", "Satin"),
    ("satin_silk", "Satin Silk"),
    ("shantoon", "Shantoon"),
    ("silk", "Silk"),
    ("silk_blend", "Silk Blend"),
    ("soft_silk", "Soft Silk"),
    ("super_net", "Super Net"),
    ("suti", "Suti"),
    ("synthetic", "Synthetic"),
    ("synthetic_crepe", "Synthetic Crepe"),
    ("taant", "Taant"),
    ("taffeta_silk", "Taffeta Silk"),
    ("tissue", "Tissue"),
    ("tussar", "Tussar"),
    ("tussar_silk", "Tussar Silk"),
    ("twill_net", "Twill Net"),
    ("velvet", "Velvet"),
    ("vichitra_silk", "Vichitra Silk"),
    ("viscose", "Viscose"),
    ("viscose_rayon", "Viscose Rayon"),
    ("viscose_silk", "Viscose Silk"),
    ("voile", "Voile"),
    ("wool", "Wool"),
]

BLOUSE_COLOR_CHOICES = [
    ("aqua blue", "Aqua Blue"),
    ("beige", "Beige"),
    ("black", "Black"),
    ("blue", "Blue"),
    ("brown", "Brown"),
    ("coral", "Coral"),
    ("cream", "Cream"),
    ("gold", "Gold"),
    ("green", "Green"),
    ("grey", "Grey"),
    ("grey melange", "Grey Melange"),
    ("khaki", "Khaki"),
    ("lavendar", "Lavendar"),
    ("maroon", "Maroon"),
    ("mehendi", "Mehendi"),
    ("metallic", "Metallic"),
    ("multicolor", "Multicolor"),
    ("mustard", "Mustard"),
    ("navy blue", "Navy Blue"),
    ("nude", "Nude"),
    ("olive", "Olive"),
    ("orange", "Orange"),
    ("peach", "Peach"),
    ("pink", "Pink"),
    ("purple", "Purple"),
    ("red", "Red"),
    ("rust", "Rust"),
    ("silver", "Silver"),
    ("teal", "Teal"),
    ("white", "White"),
    ("yellow", "Yellow"),
]

SAREE_LENGTH_SIZE_CHOICES = [
    ("5", "5"),
    ("5.1", "5.1"),
    ("5.2", "5.2"),
    ("5.3", "5.3"),
    ("5.4", "5.4"),
    ("5.5", "5.5"),
    ("5.6", "5.6"),
    ("5.7", "5.7"),
    ("5.8", "5.8"),
    ("5.9", "5.9"),
    ("6", "6"),
    ("6.1", "6.1"),
    ("6.2", "6.2"),
    ("6.3", "6.3"),
    ("8", "8"),
    ("8.8", "8.8"),
    ("9", "9"),
    ("9.6", "9.6"),
]

BLOUSE_LENGTH_SIZE_CHOICES = [
    ("0.8", "0.8"),
    ("0.9", "0.9"),
    ("1", "1"),
    ("1.1", "1.1"),
    ("1.2", "1.2"),
]

TYPE_CHOICES = [
    ("assam_silk", "Assam Silk"),
    ("bagh", "Bagh"),
    ("balaton_silk", "Balaton Silk"),
    ("baluchari", "Baluchari"),
    ("banarasi", "Banarasi"),
    ("bandhani", "Bandhani"),
    ("bangalori_silk", "Bangalori Silk"),
    ("begumpuri", "Begumpuri"),
    ("belt_saree", "Belt Saree"),
    ("bhagalpuri", "Bhagalpuri"),
    ("bishnupuri", "Bishnupuri"),
    ("bollywood", "Bollywood"),
    ("bomkai_sonepuri", "Bomkai/Sonepuri"),
    ("brasso", "Brasso"),
    ("cape_saree", "Cape Saree"),
    ("chanderi", "Chanderi"),
    ("chettinad", "Chettinad"),
    ("chikankari", "Chikankari"),
    ("christian_bride", "Christian Bride"),
    ("cowdial_sarees", "Cowdial Sarees"),
    ("crush", "Crush"),
    ("darbari", "Darbari"),
    ("dhavani", "Dhavani"),
    ("dhoti_saree", "Dhoti Saree"),
    ("durga_puja_saree", "Durga Puja Saree"),
    ("gadhwal", "Gadhwal"),
    ("gadwal", "Gadwal"),
    ("garad", "Garad"),
    ("gharchola", "Gharchola"),
    ("hakoba", "Hakoba"),
    ("half_and_half", "Half and half"),
    ("hazar_buti", "Hazar Buti"),
    ("holographic_saree", "Holographic Saree"),
    ("ikat", "Ikat"),
    ("ilkal", "Ilkal"),
    ("irkal", "Irkal"),
    ("irkal_ilkal", "Irkal / Ilkal"),
    ("jacket_koti_saree", "Jacket/Koti Saree"),
    ("kaantha", "Kaantha"),
    ("kanjeevaram", "Kanjeevaram"),
    ("kasavu", "Kasavu"),
    ("kasavu_kerala_saree", "Kasavu (Kerala Saree)"),
    ("kashmiri", "Kashmiri"),
    ("katan", "Katan"),
    ("kathpadar", "Kathpadar"),
    ("khadi", "Khadi"),
    ("khan", "Khan"),
    ("khasi_jainsem_saree", "Khasi Jainsem Saree"),
    ("konrad_mubbhagam", "Konrad And Mubbhagam"),
    ("kota", "Kota"),
    ("kotki", "Kotki"),
    ("langa_voni", "Langa Voni"),
    ("lehenga_saree", "Lehenga Saree"),
    ("leheriya", "Leheriya"),
    ("maheshwari", "Maheshwari"),
    ("maheshwari_silk", "Maheshwari Silk"),
    ("mangalagiri", "Mangalagiri"),
    ("manipuri", "Manipuri"),
    ("marble", "Marble"),
    ("matka", "Matka"),
    ("mekhela_chador", "Mekhela chador"),
    ("metallic", "Metallic"),
    ("monochrome", "Monochrome"),
    ("muga_silk", "Muga Silk"),
    ("muggu", "Muggu"),
    ("mysore_silk", "Mysore Silk"),
    ("narayan_peth", "Narayan Peth"),
    ("nauvari", "Nauvari"),
    ("no_type", "No Type"),
    ("paithani", "Paithani"),
    ("palazzo_saree", "Palazzo Saree"),
    ("panetar", "Panetar"),
    ("pasapalli", "Pasapalli"),
    ("patola", "Patola"),
    ("pochampally", "Pochampally"),
    ("ready_to_wear", "Ready to Wear"),
    ("ruffle_saree", "Ruffle Saree"),
    ("sambhalpuri", "Sambhalpuri"),
    ("sana_silk", "Sana Silk"),
    ("shaded", "Shaded"),
    ("shimmer", "Shimmer"),
    ("sungudi", "Sungudi"),
    ("swastik", "Swastik"),
    ("taant", "Taant"),
    ("tangail", "Tangail"),
    ("tripura_silk", "Tripura Silk"),
    ("tussar", "Tussar"),
    ("two_tone", "Two-Tone"),
    ("upada_pattu", "Upada Pattu"),
    ("venkatgiri", "Venkatgiri"),
    ("jamdani", "Jamdani"),
]

TRANSPARENCY_CHOICES = [
    ("no", "No"),
    ("yes", "Yes"),
]

SAREE_FABRIC_CHOICES = [
    ("acrylic", "Acrylic"),
    ("art_silk", "Art Silk"),
    ("aura_silk", "Aura Silk"),
    ("bamboo", "Bamboo"),
    ("banarasi_silk", "Banarasi Silk"),
    ("binny_silk", "Binny Silk"),
    ("brocade", "Brocade"),
    ("chambray", "Chambray"),
    ("chanderi_cotton", "Chanderi Cotton"),
    ("chanderi_silk", "Chanderi Silk"),
    ("chiffon", "Chiffon"),
    ("chinnon", "Chinnon"),
    ("cotton", "Cotton"),
    ("cotton_blend", "Cotton Blend"),
    ("cotton_cambric", "Cotton Cambric"),
    ("cotton_linen", "Cotton Linen"),
    ("cotton_silk", "Cotton Silk"),
    ("cotton_slub", "Cotton Slub"),
    ("crepe", "Crepe"),
    ("denim", "Denim"),
    ("dola_silk", "Dola Silk"),
    ("dupion_silk", "Dupion Silk"),
    ("eri_silk", "Eri Silk"),
    ("georgette", "Georgette"),
    ("italian_silk", "Italian Silk"),
    ("jacquard", "Jacquard"),
    ("jimmy_choo", "Jimmy Choo"),
    ("jute_cotton", "Jute Cotton"),
    ("jute_khadi", "Jute Khadi"),
    ("jute_silk", "Jute Silk"),
    ("kanchi_silk", "Kanchi Silk"),
    ("kanjeevaram_silk", "Kanjeevaram Silk"),
    ("khadi_cotton", "Khadi Cotton"),
    ("khadi_silk", "Khadi Silk"),
    ("khan", "Khan"),
    ("kora_muslin", "Kora Muslin"),
    ("kota_doria_cotton", "Kota Doria Cotton"),
    ("kota_doria_silk", "Kota Doria Silk"),
    ("lace", "Lace"),
    ("linen", "Linen"),
    ("linen_blend", "Linen Blend"),
    ("litchi_silk", "Litchi Silk"),
    ("lycra", "Lycra"),
    ("lycra_blend", "Lycra Blend"),
    ("malai_cotton", "Malai Cotton"),
    ("malai_silk", "Malai Silk"),
    ("muga_silk", "Muga Silk"),
    ("mulberry_silk", "Mulberry Silk"),
    ("mulmul", "Mulmul"),
    ("murshidabad_silk", "Murshidabad Silk"),
    ("muslin", "Muslin"),
    ("mysore_silk", "Mysore Silk"),
    ("net", "Net"),
    ("net_soft_net", "Net (Soft Net)"),
    ("net_supernet", "Net (Supernet)"),
    ("nylon", "Nylon"),
    ("organza", "Organza"),
    ("paper_silk", "Paper Silk"),
    ("pashmina", "Pashmina"),
    ("poly_blend", "Poly Blend"),
    ("poly_chiffon", "Poly Chiffon"),
    ("poly_crepe", "Poly Crepe"),
    ("poly_georgette", "Poly Georgette"),
    ("poly_silk", "Poly Silk"),
    ("polycotton", "Polycotton"),
    ("polyester", "Polyester"),
    ("rayon", "Rayon"),
    ("rayon_slub", "Rayon Slub"),
    ("sana_silk", "Sana Silk"),
    ("satin", "Satin"),
    ("satin_silk", "Satin Silk"),
    ("shantoon", "Shantoon"),
    ("silk", "Silk"),
    ("silk_blend", "Silk Blend"),
    ("simmer", "Simmer"),
    ("soft_silk", "Soft Silk"),
    ("super_net", "Super Net"),
    ("suti", "Suti"),
    ("synthetic", "Synthetic"),
    ("synthetic_crepe", "Synthetic Crepe"),
    ("taant", "Taant"),
    ("taffeta_silk", "Taffeta Silk"),
    ("tanchoi_silk", "Tanchoi Silk"),
    ("tissue", "Tissue"),
    ("tripura_silk", "Tripura Silk"),
    ("tussar", "Tussar"),
    ("tussar_silk", "Tussar Silk"),
    ("twill_net", "Twill Net"),
    ("vayal", "Vayal"),
    ("velvet", "Velvet"),
    ("vichitra_silk", "Vichitra Silk"),
    ("viscose", "Viscose"),
    ("viscose_rayon", "Viscose Rayon"),
    ("viscose_silk", "Viscose Silk"),
    ("voile", "Voile"),
    ("wool", "Wool"),
    ("zamato", "Zamato"),
]

PRINT_PATTERN_TYPE_CHOICES = [
    ("abstract", "Abstract"),
    ("ajrakh", "Ajrakh"),
    ("animal", "Animal"),
    ("applique", "Applique"),
    ("aztec", "Aztec"),
    ("bagru_print", "Bagru Print"),
    ("bandhani", "Bandhani"),
    ("batik", "Batik"),
    ("block", "Block"),
    ("bohemian", "Bohemian"),
    ("boho_saree", "Boho Saree"),
    ("botanical", "Botanical"),
    ("butterfly", "Butterfly"),
    ("checked", "Checked"),
    ("chevron", "Chevron"),
    ("colorblocked", "Colorblocked"),
    ("elephant", "Elephant"),
    ("embellished", "Embellished"),
    ("ethnic_motif", "Ethnic Motif"),
    ("floral", "Floral"),
    ("foil", "Foil"),
    ("geometric", "Geometric"),
    ("gradient", "Gradient"),
    ("graphic", "Graphic"),
    ("hand_painted", "Hand Painted"),
    ("herringbone", "Herringbone"),
    ("houndstooth", "Houndstooth"),
    ("ikat", "Ikat"),
    ("kalamkari", "Kalamkari"),
    ("leheriya", "Leheriya"),
    ("leopard", "Leopard"),
    ("madhubani", "Madhubani"),
    ("micro", "Micro"),
    ("moti_work", "Moti Work"),
    ("nath", "Nath"),
    ("newspaper_print", "Newspaper Print"),
    ("paisley", "Paisley"),
    ("peacock", "Peacock"),
    ("phulkari", "Phulkari"),
    ("polka_dot", "Polka Dot"),
    ("quirky", "Quirky"),
    ("ribbon", "Ribbon"),
    ("scenic", "Scenic"),
    ("shibori", "Shibori"),
    ("solid", "Solid"),
    ("stripe", "Stripe"),
    ("tie_and_dye", "Tie and Dye"),
    ("tiger", "Tiger"),
    ("tribal", "Tribal"),
    ("warli", "Warli"),
    ("woven_design", "Woven Design"),
    ("zari_woven", "Zari Woven"),
    ("zari_butta", "Zari butta"),
    ("zebra", "Zebra"),
]

BORDER_CHOICES = [
    ("embellished", "Embellished"),
    ("embroidered", "Embroidered"),
    ("lace", "Lace"),
    ("no_border", "No Border"),
    ("printed", "Printed"),
    ("solid", "Solid"),
    ("temple_border", "Temple Border"),
    ("woven_design", "Woven Design"),
    ("zari", "Zari"),
]

BLOUSE_CHOICES = [
    ("running_blouse", "Running Blouse"),
    ("saree_with_multiple_blouse", "Saree with Multiple Blouse"),
    ("semi_stitched_blouse", "Semi-Stitched Blouse"),
    ("separate_blouse_piece", "Separate Blouse Piece"),
    ("stitched_blouse", "Stitched Blouse"),
    ("without_blouse", "Without Blouse"),
]


class SKU(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT)
    vendor = models.ForeignKey(Profile, on_delete=models.PROTECT)
    supplier = models.CharField(max_length=50, null=True, blank=True)

    gender = models.ForeignKey(Gender, on_delete=models.PROTECT)
    color = models.ForeignKey(Color, on_delete=models.PROTECT)
    article_type = models.ForeignKey("Article_Type", on_delete=models.PROTECT)
    style_no = models.CharField(max_length=4, null=True, blank=True)
    style_description = models.CharField(max_length=500, null=True, blank=True)
    style_id = models.CharField(max_length=15, null=True, blank=True)
    size = models.ForeignKey(Size, on_delete=models.PROTECT)
    ref_no = models.CharField(max_length=40, null=True, blank=True)
    hsn = models.CharField(max_length=8, null=True, blank=True)
    purchase_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    sale_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    mrp = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    van = models.CharField(max_length=20, null=True, blank=True)
    sku = models.CharField(max_length=18, unique=True, null=True, blank=True)
    old_sku = models.CharField(max_length=30, null=True, blank=True)
    ean = models.CharField(max_length=20, null=True, blank=True)
    product_image_link_1 = models.URLField(null=True, blank=True)
    product_image_link_2 = models.URLField(null=True, blank=True)
    product_image_link_3 = models.URLField(null=True, blank=True)
    product_image_link_4 = models.URLField(null=True, blank=True)
    product_image_link_5 = models.URLField(null=True, blank=True)
    product_image_link_6 = models.URLField(null=True, blank=True)
    barcode_image = models.ImageField(upload_to="barcode_image/", null=True, blank=True)
    live_status = models.BooleanField(default=False)
    image_urls = models.JSONField(default=list, null=True, blank=True)
    blouse = models.CharField(
        max_length=50, choices=BLOUSE_CHOICES, null=True, blank=True
    )
    border = models.CharField(
        max_length=50, choices=BORDER_CHOICES, null=True, blank=True
    )
    print_or_pattern_type = models.CharField(
        max_length=50, choices=PRINT_PATTERN_TYPE_CHOICES, null=True, blank=True
    )
    saree_fabric = models.CharField(
        max_length=50, choices=SAREE_FABRIC_CHOICES, null=True, blank=True
    )
    transparency = models.CharField(
        max_length=50, choices=TRANSPARENCY_CHOICES, null=True, blank=True
    )
    type = models.CharField(max_length=50, choices=TYPE_CHOICES, null=True, blank=True)
    blouse_length = models.CharField(
        max_length=50, choices=BLOUSE_LENGTH_SIZE_CHOICES, null=True, blank=True
    )
    saree_length = models.CharField(
        max_length=50, choices=SAREE_LENGTH_SIZE_CHOICES, null=True, blank=True
    )
    blouse_color = models.CharField(
        max_length=50, choices=BLOUSE_COLOR_CHOICES, null=True, blank=True
    )
    blouse_fabric = models.CharField(
        max_length=50, choices=BLOUSE_FABRIC_CHOICES, null=True, blank=True
    )
    blouse_pattern = models.CharField(
        max_length=50, choices=BLOUSE_PATTERN_CHOICES, null=True, blank=True
    )
    border_width = models.CharField(
        max_length=50, choices=BORDER_WIDTH_CHOICES, null=True, blank=True
    )
    loom_type = models.CharField(
        max_length=50, choices=LOOM_TYPE_CHOICES, null=True, blank=True
    )
    occasion = models.CharField(
        max_length=50, choices=OCCASION_CHOICES, null=True, blank=True
    )
    ornamentation = models.CharField(
        max_length=50, choices=ORNAMENTATION_CHOICES, null=True, blank=True
    )
    pallu_details = models.CharField(
        max_length=50, choices=PALLU_DETAILS_CHOICES, null=True, blank=True
    )
    pattern = models.CharField(
        max_length=50, choices=DESIGN_PATTERN_CHOICES, null=True, blank=True
    )
    key_words = models.CharField(max_length=355, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return str(self.sku)

    def save(self, *args, **kwargs):

        # Style No
        if self.style_no:
            self.style_no = str(self.style_no).zfill(4)
        else:
            self.style_no = "0000"

        # ===========================
        # Generate SKU
        # ===========================
        generated_sku = f"{self.ref_no}-{self.color}"

        # Check duplicate SKU (excluding current record)
        sku_value = generated_sku
        while SKU.objects.exclude(pk=self.pk).filter(sku=sku_value).exists():
            sku_value = f"{generated_sku}-{int(time.time())}"

        self.sku = sku_value

        # ===========================
        # Generate VAN
        # ===========================
        self.van = f"{self.ref_no}-{self.color}"

        # ===========================
        # Generate EAN
        # ===========================
        self.ean = f"{self.brand.abb}-{self.ref_no}-{self.color}"

        # ===========================
        # Barcode
        # ===========================
        old_instance = None
        if self.pk:
            old_instance = SKU.objects.filter(pk=self.pk).first()

        if not self.barcode_image or not old_instance or old_instance.ean != self.ean:
            self.generate_barcode()

        super().save(*args, **kwargs)

    def generate_barcode(self):
        """Generate Code128 barcode using the EAN field."""

        if not self.ean:
            return

        code128 = barcode.get("code128", str(self.ean), writer=ImageWriter())

        options = {
            "module_width": 0.2,
            "module_height": 10,
            "font_size": 10,
            "text_distance": 3,
            "quiet_zone": 2.5,
            "write_text": True,
        }

        buffer = BytesIO()
        code128.write(buffer, options)
        buffer.seek(0)

        self.barcode_image.save(f"{self.ean}.png", File(buffer), save=False)


class VMS(models.Model):
    VIDEO_TYPE_CHOICES = (
        ("forward", "Forward"),
        ("return", "Return"),
    )
    vendor = models.ForeignKey(Profile, on_delete=models.PROTECT, null=True, blank=True)
    tracking_id = models.CharField(
        max_length=50, null=True, blank=True
    )  # e.g., 'purchase', 'sale', 'return'
    video_file = models.FileField(upload_to="videos/")
    video_type = models.CharField(
        max_length=20, choices=VIDEO_TYPE_CHOICES, default="forward"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Video [{self.video_type}] for {self.tracking_id}"

    def delete(self, *args, **kwargs):
        if self.video_file:
            self.video_file.delete(save=False)
        super().delete(*args, **kwargs)

    @classmethod
    def delete_old_videos(cls):
        expiry_date = timezone.now() - timedelta(days=0)

        old_videos = cls.objects.filter(created_at__lt=expiry_date)

        for video in old_videos:
            if video.video_file:
                video.video_file.delete(save=False)
            video.delete()


from django.db import models


class MarketplaceMapping(models.Model):
    MARKETPLACE_CHOICES = (
        ("MEESHO", "Meesho"),
        ("FLIPKART", "Flipkart"),
        ("AMAZON", "Amazon"),
        ("MYNTRA", "Myntra"),
        ("SNAPDEAL", "Snapdeal"),
        ("MYSMME", "Mysmme"),
        ("NYKAA", "Nykaa"),
    )

    ATTRIBUTE_CHOICES = (
        ("COLOR", "Color"),
        ("BLOUSE_COLOR", "Blouse Color"),
        ("TECHNIQUE", "Technique"),
        ("OCCASION", "Occasion"),
        ("SAREE_FABRIC", "Saree Fabric"),
        ("BLOUSE_FABRIC", "Blouse Fabric"),
        ("BLOUSE", "Blouse"),
        ("PATTERN", "Pattern"),
        ("PRINT_OR_PATTERN_TYPE", "Print Or Pattern Type"),
        ("ORNAMENTATION", "Ornamentation"),
        ("BORDER", "Border"),
        ("BLOUSE_PATTERN", "Blouse Pattern"),
        ("PALLU_DETAILS", "Pallu Details"),
        ("BORDER_WIDTH", "Border Width"),
    )

    marketplace = models.CharField(
        max_length=50, choices=MARKETPLACE_CHOICES, db_index=True
    )
    attribute = models.CharField(
        max_length=100, choices=ATTRIBUTE_CHOICES, db_index=True
    )
    source_value = models.CharField(max_length=255)
    mapped_value = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (
            "marketplace",
            "attribute",
            "source_value",
        )

        indexes = (models.Index(fields=["marketplace", "attribute", "source_value"]),)

    def __str__(self):
        return (
            f"{self.marketplace} - "
            f"{self.attribute} - "
            f"{self.source_value} → "
            f"{self.mapped_value}"
        )


class SKUVideo(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("generating", "Generating"),
        ("merging", "Merging"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]

    sku = models.OneToOneField(
        SKU,
        on_delete=models.CASCADE,
        related_name="video",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )

    video_url = models.URLField(
        null=True,
        blank=True,
    )

    error_message = models.TextField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class SKUVideoClip(models.Model):
    video = models.ForeignKey(
        SKUVideo,
        on_delete=models.CASCADE,
        related_name="clips",
    )

    image_url = models.URLField()

    clip_url = models.URLField(
        null=True,
        blank=True,
    )

    sequence = models.PositiveIntegerField()

    status = models.CharField(
        max_length=20,
        default="pending",
    )

    error_message = models.TextField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sequence"]
        unique_together = ["video", "sequence"]


# ============================================================
# OCTO MARKETPLACE FINANCE - ACCOUNTS AND ORDERS
# ============================================================


class MarketplaceAccount(models.Model):
    class Marketplace(models.TextChoices):
        MYNTRA = "MYNTRA", "Myntra"
        MEESHO = "MEESHO", "Meesho"
        FLIPKART = "FLIPKART", "Flipkart"
        AMAZON = "AMAZON", "Amazon"
        NYKAA = "NYKAA", "Nykaa"
        AJIO = "AJIO", "Ajio"
        SNAPDEAL = "SNAPDEAL", "Snapdeal"
        MYSMME = "MYSMME", "MYSMME"

    seller = models.ForeignKey(
        "accounts.Profile",
        on_delete=models.PROTECT,
        related_name="marketplace_accounts",
    )
    marketplace = models.CharField(
        max_length=30,
        choices=Marketplace.choices,
        db_index=True,
    )
    seller_account_id = models.CharField(max_length=150)
    account_name = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["seller", "marketplace", "seller_account_id"],
                name="unique_marketplace_seller_account",
            ),
        ]

    def __str__(self):
        return f"{self.marketplace} - {self.seller_account_id}"


class MarketplaceOrder(models.Model):
    class Status(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        CREATED = "created", "Created"
        CONFIRMED = "confirmed", "Confirmed"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"
        RTO_INITIATED = "rto_initiated", "RTO Initiated"
        MIXED = "mixed", "Mixed Item Statuses"
        RTO_COMPLETE = "rto_complete", "RTO Complete"
        RTO_LOCKED = "rto_locked", "RTO Locked"
        RTO_OFD = "rto_ofd", "RTO OFD"
        RTO_DELIVERY_FAILED = "rto_delivery_failed", "RTO Delivery Failed"
        READY_TO_SHIP = "ready_to_ship", "Ready to Ship"
        CUSTOMER_RETURN = "customer_return", "Customer Return"
        LOST = "lost", "Lost"

    seller = models.ForeignKey(
        "accounts.Profile",
        on_delete=models.PROTECT,
        related_name="marketplace_orders",
    )
    marketplace_account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    marketplace_order_id = models.CharField(max_length=200)
    order_date = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNKNOWN,
        db_index=True,
    )
    order_source = models.CharField(max_length=100, blank=True)
    customer_state = models.CharField(max_length=100, blank=True)
    packet_id = models.CharField(max_length=200, blank=True, db_index=True)
    credit_reason = models.CharField(max_length=300, blank=True)
    last_imported_at = models.DateTimeField(null=True, blank=True)

    currency = models.CharField(max_length=3, default="INR")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["marketplace_account", "marketplace_order_id"],
                name="unique_marketplace_order_reference",
            ),
        ]
        indexes = [
            models.Index(fields=["seller", "order_date"]),
        ]

    def __str__(self):
        return self.marketplace_order_id


class MarketplaceOrderItem(models.Model):
    order = models.ForeignKey(
        MarketplaceOrder,
        on_delete=models.PROTECT,
        related_name="items",
    )
    marketplace_order_item_id = models.CharField(max_length=200)
    seller_sku = models.CharField(max_length=200, db_index=True)
    product_name = models.CharField(max_length=300, blank=True)
    marketplace_catalog_id = models.CharField(max_length=200, blank=True, db_index=True)
    size = models.CharField(max_length=100, blank=True)
    supplier_listed_price = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    supplier_discounted_price = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    raw_data = models.JSONField(default=dict, blank=True)

    internal_sku = models.ForeignKey(
        "SKU",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="marketplace_order_items",
    )

    class PriceBasis(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        UNIT = "unit", "Per Unit"
        LINE = "line", "Order Line Total"

    reported_price_basis = models.CharField(
        max_length=20,
        choices=PriceBasis.choices,
        default=PriceBasis.UNKNOWN,
    )

    status = models.CharField(
        max_length=20,
        choices=MarketplaceOrder.Status.choices,
        default=MarketplaceOrder.Status.UNKNOWN,
        db_index=True,
    )

    reported_status = models.CharField(
        max_length=300,
        blank=True,
        default="",
    )

    marketplace_release_id = models.CharField(
        max_length=200,
        blank=True,
        default="",
        db_index=True,
    )

    reported_mrp = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    reported_final_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    reported_seller_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    class QuantityBasis(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        REPORTED = "reported", "Reported Quantity"
        ASSUMED_ONE = (
            "assumed_one_per_line",
            "Assumed One Per Line",
        )

    quantity_basis = models.CharField(
        max_length=30,
        choices=QuantityBasis.choices,
        default=QuantityBasis.UNKNOWN,
    )

    lifecycle_dates = models.JSONField(
        default=dict,
        blank=True,
    )

    quantity = models.PositiveIntegerField(default=1)
    unit_selling_price = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    unit_purchase_cost = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    tax_amount = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    discount_amount = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    last_report_generated_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["order", "marketplace_order_item_id"],
                name="unique_marketplace_order_item_reference",
            ),
        ]

    def __str__(self):
        return f"{self.order.marketplace_order_id} - {self.seller_sku}"


# ============================================================
# OCTO MARKETPLACE FINANCE - RETURNS AND RTO
# ============================================================


class MarketplaceReturn(models.Model):
    class ReturnType(models.TextChoices):
        CUSTOMER_RETURN = "customer_return", "Customer Return"
        RTO = "rto", "Return to Origin"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        IN_TRANSIT = "in_transit", "In Transit"
        RECEIVED = "received", "Received"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        CLOSED = "closed", "Closed"

    order = models.ForeignKey(
        MarketplaceOrder,
        on_delete=models.PROTECT,
        related_name="returns",
    )
    marketplace_return_id = models.CharField(
        max_length=200,
        blank=True,
    )
    return_type = models.CharField(
        max_length=30,
        choices=ReturnType.choices,
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.REQUESTED,
        db_index=True,
    )
    reason = models.TextField(blank=True)
    tracking_id = models.CharField(max_length=200, blank=True)
    requested_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["order", "return_type"]),
            models.Index(fields=["marketplace_return_id"]),
        ]

    def __str__(self):
        return f"{self.order.marketplace_order_id} - {self.return_type} - {self.status}"


class MarketplaceReturnItem(models.Model):
    marketplace_return = models.ForeignKey(
        MarketplaceReturn,
        on_delete=models.PROTECT,
        related_name="items",
    )
    order_item = models.ForeignKey(
        MarketplaceOrderItem,
        on_delete=models.PROTECT,
        related_name="return_items",
    )
    quantity = models.PositiveIntegerField(default=1)
    refund_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )
    return_shipping_charge = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )
    other_charges = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["marketplace_return", "order_item"],
                name="unique_marketplace_return_item",
            ),
        ]

    def __str__(self):
        return f"{self.order_item.seller_sku} - {self.marketplace_return.return_type}"


# ============================================================
# OCTO MARKETPLACE FINANCE - SETTLEMENTS AND PAYMENTS
# ============================================================


class MarketplaceSettlement(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        RECONCILED = "reconciled", "Reconciled"

    marketplace_account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="settlements",
    )
    settlement_reference = models.CharField(max_length=200)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    expected_payment_date = models.DateField(null=True, blank=True)
    expected_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["marketplace_account", "settlement_reference"],
                name="unique_marketplace_settlement",
            ),
        ]

    def reconciliation_summary(self):
        from decimal import Decimal

        from django.db.models import Sum

        lines = self.lines.aggregate(
            total=Sum("amount"),
        )
        payments = self.payments.aggregate(
            total=Sum("amount"),
        )

        zero = Decimal("0.00")

        net_payable = lines["total"] or zero
        payment_received = payments["total"] or zero

        gross_sales = (
            self.lines.filter(line_type="sale").aggregate(total=Sum("amount"))["total"]
            or zero
        )

        deductions = (
            self.lines.filter(amount__lt=0).aggregate(total=Sum("amount"))["total"]
            or zero
        )

        outstanding = net_payable - payment_received
        variance = net_payable - self.expected_amount

        if not self.lines.exists():
            reconciliation_status = "pending_data"
        elif outstanding == zero and variance == zero:
            reconciliation_status = "reconciled"
        elif payment_received == zero:
            reconciliation_status = "unpaid"
        elif outstanding > zero:
            reconciliation_status = "partially_paid"
        else:
            reconciliation_status = "overpaid"

        return {
            "gross_sales": gross_sales,
            "total_deductions": abs(deductions),
            "net_payable": net_payable,
            "payment_received": payment_received,
            "outstanding": outstanding,
            "variance": variance,
            "reconciliation_status": reconciliation_status,
        }

    def __str__(self):
        return self.settlement_reference


class MarketplaceSettlementLine(models.Model):
    class LineType(models.TextChoices):
        SALE = "sale", "Sale"
        COMMISSION = "commission", "Commission"
        SHIPPING = "shipping", "Shipping"
        REFUND = "refund", "Refund"
        RETURN_CHARGE = "return_charge", "Return Charge"
        GST = "gst", "GST"
        TCS = "tcs", "TCS"
        TDS = "tds", "TDS"
        ADJUSTMENT = "adjustment", "Adjustment"
        OTHER = "other", "Other"

    settlement = models.ForeignKey(
        MarketplaceSettlement,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    order = models.ForeignKey(
        MarketplaceOrder,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="settlement_lines",
    )
    line_type = models.CharField(
        max_length=30,
        choices=LineType.choices,
        db_index=True,
    )
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    transaction_reference = models.CharField(max_length=200, blank=True)

    source_transaction_id = models.CharField(
        max_length=250,
        null=True,
        blank=True,
    )

    transaction_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["settlement", "source_transaction_id"],
                name="unique_settlement_source_transaction",
            ),
        ]
        indexes = [
            models.Index(fields=["settlement", "line_type"]),
            models.Index(fields=["transaction_reference"]),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()

        if self.order_id and self.settlement_id:
            if (
                self.order.marketplace_account_id
                != self.settlement.marketplace_account_id
            ):
                raise ValidationError(
                    {
                        "order": (
                            "Order marketplace account must match "
                            "the settlement marketplace account."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        if self.source_transaction_id is not None:
            self.source_transaction_id = self.source_transaction_id.strip() or None

        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.line_type} - {self.amount}"


class MarketplacePayment(models.Model):
    settlement = models.ForeignKey(
        MarketplaceSettlement,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    bank_reference = models.CharField(
        max_length=200,
        blank=True,
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["payment_date"]),
            models.Index(fields=["bank_reference"]),
        ]

    def __str__(self):
        return f"{self.settlement.settlement_reference} - {self.amount}"


# ============================================================
# OCTO MARKETPLACE - REPORT IMPORT HISTORY
# ============================================================

from main.octo_storage import get_octo_storage


class MarketplaceImportBatch(models.Model):
    class ReportType(models.TextChoices):
        ORDERS = "orders", "Order Report"
        RETURNS = "returns", "Return Report"
        RTO = "rto", "RTO Report"
        SETTLEMENT = "settlement", "Settlement Report"
        GST = "gst", "GST Report"
        BANK = "bank", "Bank Statement"
        ADS = "ads", "Advertisement Report"
        CLAIMS = "claims", "Claims Report"
        OTHER = "other", "Other Report"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        PARTIAL = "partial", "Partially Completed"
        FAILED = "failed", "Failed"

    marketplace_account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="import_batches",
    )

    report_type = models.CharField(
        max_length=30,
        choices=ReportType.choices,
        db_index=True,
    )

    file_name = models.CharField(max_length=255)

    original_file = models.FileField(
        storage=get_octo_storage,
        upload_to="octo/",
        max_length=500,
        blank=True,
    )

    file_size = models.PositiveBigIntegerField(default=0)

    file_format = models.CharField(
        max_length=20,
        blank=True,
    )

    sheet_count = models.PositiveIntegerField(default=0)

    file_metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    file_checksum = models.CharField(
        max_length=64,
        blank=True,
        db_index=True,
    )

    class VersionSource(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        FILENAME = "filename", "Report Filename"
        METADATA = "metadata", "Report Metadata"
        MANUAL = "manual", "User Declared"

    report_generated_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    report_version_source = models.CharField(
        max_length=20,
        choices=VersionSource.choices,
        default=VersionSource.UNKNOWN,
    )

    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)

    total_rows = models.PositiveIntegerField(default=0)
    created_rows = models.PositiveIntegerField(default=0)
    updated_rows = models.PositiveIntegerField(default=0)
    skipped_rows = models.PositiveIntegerField(default=0)
    failed_rows = models.PositiveIntegerField(default=0)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    uploaded_by = models.ForeignKey(
        __import__("django.conf", fromlist=["settings"]).settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="octo_import_batches",
    )

    error_details = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "marketplace_account",
                    "file_checksum",
                ],
                condition=~models.Q(file_checksum=""),
                name="unique_octo_account_file_checksum",
            ),
        ]
        indexes = [
            models.Index(fields=["marketplace_account", "report_type"]),
            models.Index(
                fields=["marketplace_account", "report_type", "file_checksum"]
            ),
        ]

    def __str__(self):
        return f"{self.marketplace_account} - {self.report_type} - {self.file_name}"


class MarketplaceRawData(models.Model):
    import_batch = models.ForeignKey(
        MarketplaceImportBatch,
        on_delete=models.PROTECT,
        related_name="raw_rows",
    )

    sheet_name = models.CharField(max_length=255)

    sheet_index = models.PositiveIntegerField(default=0)

    row_number = models.PositiveIntegerField()

    row_data = models.JSONField(default=list)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sheet_index", "row_number"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "import_batch",
                    "sheet_index",
                    "row_number",
                ],
                name="unique_octo_raw_row_position",
            ),
        ]

    def __str__(self):
        return (
            f"Batch {self.import_batch_id} - {self.sheet_name} - Row {self.row_number}"
        )


class MarketplaceSKUMapping(models.Model):
    class MappingMethod(models.TextChoices):
        EXACT = "exact", "Exact SKU Match"
        MANUAL = "manual", "Manual Mapping"
        IMPORTED = "imported", "Imported Mapping"

    marketplace_account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="sku_mappings",
    )

    marketplace_sku = models.CharField(max_length=200)

    internal_sku = models.ForeignKey(
        "SKU",
        on_delete=models.PROTECT,
        related_name="marketplace_sku_mappings",
    )

    mapping_method = models.CharField(
        max_length=20,
        choices=MappingMethod.choices,
        default=MappingMethod.MANUAL,
    )

    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    verified_by = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_octo_sku_mappings",
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "marketplace_account",
                    "marketplace_sku",
                ],
                name="unique_octo_account_sku_mapping",
            ),
        ]

    def clean(self):
        super().clean()

        from django.core.exceptions import ValidationError

        if self.marketplace_account_id and self.internal_sku_id:
            seller_id = self.marketplace_account.seller_id

            if self.internal_sku.vendor_id != seller_id:
                authorized = OctoSharedSKUAccess.objects.filter(
                    seller_id=seller_id,
                    sku_id=self.internal_sku_id,
                    is_active=True,
                    sku__vendor__isnull=False,
                ).exists()

                if not authorized:
                    raise ValidationError(
                        {
                            "internal_sku": (
                                "SKU must belong to the marketplace "
                                "account seller or have active "
                                "shared SKU authorization."
                            ),
                        }
                    )

    def __str__(self):
        return f"{self.marketplace_sku} - {self.internal_sku}"


class MarketplaceProcessingRun(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        PARTIAL = "partial", "Partially Completed"
        FAILED = "failed", "Failed"

    import_batch = models.ForeignKey(
        MarketplaceImportBatch,
        on_delete=models.PROTECT,
        related_name="processing_runs",
    )

    processor_name = models.CharField(max_length=100)
    processor_version = models.CharField(max_length=30)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    total_rows = models.PositiveIntegerField(default=0)
    created_rows = models.PositiveIntegerField(default=0)
    updated_rows = models.PositiveIntegerField(default=0)
    skipped_rows = models.PositiveIntegerField(default=0)
    failed_rows = models.PositiveIntegerField(default=0)

    error_details = models.JSONField(
        default=list,
        blank=True,
    )

    processing_metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    processed_by = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="octo_processing_runs",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Run {self.pk} - Batch {self.import_batch_id}"


class MarketplaceOrderObservation(models.Model):
    raw_row = models.ForeignKey(
        MarketplaceRawData,
        on_delete=models.PROTECT,
        related_name="order_observations",
    )

    processing_run = models.ForeignKey(
        MarketplaceProcessingRun,
        on_delete=models.PROTECT,
        related_name="order_observations",
    )

    order_item = models.ForeignKey(
        MarketplaceOrderItem,
        on_delete=models.PROTECT,
        related_name="observations",
    )

    reported_status = models.CharField(
        max_length=300,
        db_index=True,
    )

    normalized_status = models.CharField(
        max_length=20,
        choices=MarketplaceOrder.Status.choices,
        default=MarketplaceOrder.Status.UNKNOWN,
    )

    reported_quantity = models.PositiveIntegerField()

    reported_listed_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    reported_discounted_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    report_generated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    observed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["raw_row", "order_item"],
                name="unique_octo_row_item_observation",
            ),
        ]

        ordering = ["-observed_at", "-id"]

    def clean(self):
        super().clean()

        from django.core.exceptions import ValidationError

        if self.raw_row_id and self.processing_run_id:
            if self.raw_row.import_batch_id != self.processing_run.import_batch_id:
                raise ValidationError(
                    "Raw row and processing run must belong to the same report."
                )

        if self.raw_row_id and self.order_item_id:
            if (
                self.raw_row.import_batch.marketplace_account_id
                != self.order_item.order.marketplace_account_id
            ):
                raise ValidationError(
                    "Order and raw report must belong to the same marketplace account."
                )

    def __str__(self):
        return f"{self.order_item_id} - {self.reported_status}"


# ============================================================
# OCTO - AWB AND SHIPMENT MAPPING
# ============================================================


class MarketplaceShipment(models.Model):
    class ShipmentType(models.TextChoices):
        UNKNOWN = "unknown", "Not Verified"
        FORWARD = "forward", "Forward Shipment"
        CUSTOMER_RETURN = "customer_return", "Customer Return"
        RTO = "rto", "Return to Origin"
        CANCELLED_RETURN = "cancelled_return", "Cancellation Return"

    class MappingSource(models.TextChoices):
        MANUAL = "manual", "Manual Verification"
        REPORT = "report", "Marketplace Report"
        LABEL = "label", "Shipping Label"

    marketplace_account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="shipments",
    )

    awb_number = models.CharField(
        max_length=200,
        db_index=True,
    )

    courier_name = models.CharField(
        max_length=150,
        blank=True,
        default="",
    )

    shipment_type = models.CharField(
        max_length=30,
        choices=ShipmentType.choices,
        default=ShipmentType.UNKNOWN,
        db_index=True,
    )

    mapping_source = models.CharField(
        max_length=20,
        choices=MappingSource.choices,
        default=MappingSource.MANUAL,
    )

    source_batch = models.ForeignKey(
        MarketplaceImportBatch,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="shipments",
    )

    is_verified = models.BooleanField(default=False)

    verified_by = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_marketplace_shipments",
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "marketplace_account",
                    "courier_name",
                    "awb_number",
                    "shipment_type",
                ],
                name="unique_octo_shipment_awb",
            ),
            models.CheckConstraint(
                condition=~models.Q(awb_number=""),
                name="octo_shipment_awb_not_empty",
            ),
        ]

    def clean(self):
        super().clean()

        from django.core.exceptions import ValidationError

        self.awb_number = self.awb_number.strip()
        self.courier_name = self.courier_name.strip()

        if not self.awb_number:
            raise ValidationError({"awb_number": "AWB number is required."})

        if self.source_batch_id:
            if self.source_batch.marketplace_account_id != self.marketplace_account_id:
                raise ValidationError("Shipment and report accounts must match.")

        if self.is_verified:
            if not self.verified_by_id or not self.verified_at:
                raise ValidationError("Verification requires user and timestamp.")

    def __str__(self):
        return f"{self.awb_number} - {self.shipment_type}"


class MarketplaceShipmentItem(models.Model):
    shipment = models.ForeignKey(
        MarketplaceShipment,
        on_delete=models.PROTECT,
        related_name="items",
    )

    order_item = models.ForeignKey(
        MarketplaceOrderItem,
        on_delete=models.PROTECT,
        related_name="shipment_items",
    )

    quantity = models.PositiveIntegerField(default=1)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["shipment", "order_item"],
                name="unique_octo_shipment_order_item",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="octo_shipment_item_positive_qty",
            ),
        ]

    def clean(self):
        super().clean()

        from django.core.exceptions import ValidationError

        if self.shipment_id and self.order_item_id:
            if (
                self.shipment.marketplace_account_id
                != self.order_item.order.marketplace_account_id
            ):
                raise ValidationError("Shipment and order accounts must match.")

            if self.quantity > self.order_item.quantity:
                raise ValidationError(
                    {"quantity": "Quantity exceeds ordered quantity."}
                )

    def __str__(self):
        return f"{self.shipment.awb_number} - {self.order_item.seller_sku}"


# ============================================================
# OCTO - ACTUAL WAREHOUSE RETURN RECEIVING
# ============================================================


class MarketplaceWarehouseReceipt(models.Model):
    class Status(models.TextChoices):
        UNMATCHED = "unmatched", "AWB Not Mapped"
        PENDING_QC = "pending_qc", "Pending QC"
        COMPLETED = "completed", "QC Completed"
        DISPUTED = "disputed", "Disputed"
        VOID = "void", "Voided"

    marketplace_account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="warehouse_receipts",
    )

    shipment = models.OneToOneField(
        MarketplaceShipment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="warehouse_receipt",
    )

    awb_number = models.CharField(
        max_length=200,
        db_index=True,
    )

    courier_name = models.CharField(
        max_length=150,
        blank=True,
        default="",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNMATCHED,
        db_index=True,
    )

    received_at = models.DateTimeField(
        default=timezone.now,
        db_index=True,
    )

    received_by = models.ForeignKey(
        "auth.User",
        on_delete=models.PROTECT,
        related_name="marketplace_warehouse_receipts",
    )

    qc_by = models.ForeignKey(
        "auth.User",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="marketplace_receipt_qc",
    )

    qc_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    remarks = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-received_at", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "marketplace_account",
                    "courier_name",
                    "awb_number",
                ],
                name="unique_octo_warehouse_receipt_awb",
            ),
            models.CheckConstraint(
                condition=~models.Q(awb_number=""),
                name="octo_receipt_awb_not_empty",
            ),
        ]

    def clean(self):
        super().clean()

        from django.core.exceptions import ValidationError

        self.awb_number = self.awb_number.strip()
        self.courier_name = self.courier_name.strip()

        if not self.awb_number:
            raise ValidationError("AWB number is required.")

        if self.shipment_id:
            if self.shipment.marketplace_account_id != self.marketplace_account_id:
                raise ValidationError("Shipment and receipt accounts must match.")

            if self.shipment.awb_number != self.awb_number:
                raise ValidationError("Shipment and receipt AWB must match.")

            if self.shipment.courier_name != self.courier_name:
                raise ValidationError("Shipment and receipt courier must match.")

        if self.status == self.Status.COMPLETED:
            if not self.shipment_id:
                raise ValidationError("Shipment mapping is required before completion.")

            if not self.shipment.is_verified:
                raise ValidationError("Shipment mapping must be verified.")

            if not self.qc_by_id or not self.qc_at:
                raise ValidationError("QC user and timestamp are required.")

    def __str__(self):
        return f"{self.awb_number} - {self.status}"


class MarketplaceWarehouseReceiptItem(models.Model):
    receipt = models.ForeignKey(
        MarketplaceWarehouseReceipt,
        on_delete=models.PROTECT,
        related_name="items",
    )

    shipment_item = models.ForeignKey(
        MarketplaceShipmentItem,
        on_delete=models.PROTECT,
        related_name="receipt_items",
    )

    expected_quantity = models.PositiveIntegerField()

    received_quantity = models.PositiveIntegerField(default=0)

    good_quantity = models.PositiveIntegerField(default=0)

    damaged_quantity = models.PositiveIntegerField(default=0)

    wrong_product_quantity = models.PositiveIntegerField(default=0)

    remarks = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["receipt", "shipment_item"],
                name="unique_octo_receipt_shipment_item",
            ),
            models.CheckConstraint(
                condition=models.Q(expected_quantity__gt=0),
                name="octo_receipt_expected_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    received_quantity__gte=(
                        models.F("good_quantity")
                        + models.F("damaged_quantity")
                        + models.F("wrong_product_quantity")
                    )
                ),
                name="octo_receipt_qc_qty_valid",
            ),
        ]

    @property
    def missing_quantity(self):
        return max(
            self.expected_quantity - self.received_quantity,
            0,
        )

    @property
    def excess_quantity(self):
        return max(
            self.received_quantity - self.expected_quantity,
            0,
        )

    @property
    def pending_qc_quantity(self):
        return (
            self.received_quantity
            - self.good_quantity
            - self.damaged_quantity
            - self.wrong_product_quantity
        )

    def clean(self):
        super().clean()

        from django.core.exceptions import ValidationError

        if self.receipt_id and self.shipment_item_id:
            if self.receipt.shipment_id != self.shipment_item.shipment_id:
                raise ValidationError(
                    "Receipt item must belong to the mapped shipment."
                )

            if self.expected_quantity != self.shipment_item.quantity:
                raise ValidationError("Expected quantity must match shipment quantity.")

        if self.pending_qc_quantity < 0:
            raise ValidationError("QC quantities exceed physically received quantity.")

    def __str__(self):
        return f"{self.receipt.awb_number} - {self.shipment_item.order_item.seller_sku}"


# ============================================================
# OCTO WAREHOUSE MASTER
# ============================================================


class OctoWarehouse(models.Model):
    seller = models.ForeignKey(
        "accounts.Profile",
        on_delete=models.PROTECT,
        related_name="octo_warehouses",
    )

    code = models.CharField(
        max_length=50,
    )

    name = models.CharField(
        max_length=200,
    )

    address = models.TextField(
        blank=True,
        default="",
    )

    city = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    state = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    pin_code = models.CharField(
        max_length=10,
        blank=True,
        default="",
    )

    contact_person = models.CharField(
        max_length=150,
        blank=True,
        default="",
    )

    mobile_number = models.CharField(
        max_length=20,
        blank=True,
        default="",
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["seller_id", "name", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["seller", "code"],
                name="unique_octo_warehouse_seller_code",
            ),
            models.CheckConstraint(
                condition=~models.Q(code=""),
                name="octo_warehouse_code_not_empty",
            ),
            models.CheckConstraint(
                condition=~models.Q(name=""),
                name="octo_warehouse_name_not_empty",
            ),
        ]

    def clean(self):

        from django.core.exceptions import ValidationError

        super().clean()

        self.code = (self.code or "").strip().upper()
        self.name = (self.name or "").strip()

        self.address = (self.address or "").strip()
        self.city = (self.city or "").strip()
        self.state = (self.state or "").strip()
        self.pin_code = (self.pin_code or "").strip()

        self.contact_person = (self.contact_person or "").strip()

        self.mobile_number = (self.mobile_number or "").strip()

        errors = {}

        if not self.code:
            errors["code"] = "Warehouse code is required."

        if not self.name:
            errors["name"] = "Warehouse name is required."

        if self.pin_code and (
            not self.pin_code.isascii()
            or not self.pin_code.isdigit()
            or len(self.pin_code) != 6
        ):
            errors["pin_code"] = "Enter a valid 6-digit PIN code."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):

        self.code = (self.code or "").strip().upper()
        self.name = (self.name or "").strip()

        super().save(*args, **kwargs)

    def __str__(self):

        return f"{self.code} - {self.name}"


class OctoSharedSKUAccess(models.Model):
    """
    Explicit authorization for a seller to use a SKU
    owned by another company in OCTO.

    Does not transfer product ownership or physical stock.
    """

    seller = models.ForeignKey(
        "accounts.Profile",
        on_delete=models.PROTECT,
        related_name="octo_shared_sku_access",
    )

    sku = models.ForeignKey(
        "SKU",
        on_delete=models.PROTECT,
        related_name="octo_shared_access",
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    notes = models.TextField(
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["seller_id", "sku_id"]

        constraints = [
            models.UniqueConstraint(
                fields=["seller", "sku"],
                name="octo_unique_shared_sku_access",
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()

        if self.seller_id and self.sku_id:
            if self.sku.vendor_id == self.seller_id:
                raise ValidationError(
                    {
                        "sku": (
                            "Seller already owns this SKU. "
                            "Shared access is not required."
                        ),
                    }
                )

            if not self.sku.vendor_id:
                raise ValidationError(
                    {
                        "sku": "SKU must have an existing owner.",
                    }
                )

    def __str__(self):
        return f"{self.seller_id} - {self.sku_id}"


# OCTO report connector: credentials never stored in plaintext.
class OctoReportIntegration(models.Model):
    account = models.OneToOneField("MarketplaceAccount", on_delete=models.CASCADE, related_name="report_integration")
    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    report_ref = models.CharField(max_length=32)
    enabled = models.BooleanField(default=True)
    expires_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)
    last_verified_at = models.DateTimeField(null=True, blank=True, editable=False)


class OctoReportSync(models.Model):
    integration = models.ForeignKey(OctoReportIntegration, on_delete=models.CASCADE, related_name="sync_history")
    batch = models.ForeignKey("MarketplaceImportBatch", on_delete=models.SET_NULL, null=True, blank=True)
    filename = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=24, default="received")
    detail = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)


# ============================================================
# OCTO UNIVERSAL CONNECTION ENGINE
# ============================================================


class OctoMarketplaceConnection(models.Model):

    class Method(models.TextChoices):
        MANUAL = "manual", "Manual Report"
        BROWSER = "browser", "Authorized Browser"
        API = "api", "Official API"

    class Status(models.TextChoices):
        NOT_CONFIGURED = "not_configured", "Not Configured"
        AUTH_REQUIRED = "auth_required", "Authorization Required"
        AUTHORIZED = "authorized", "Authorized"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"
        ERROR = "error", "Error"

    account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="octo_connections",
    )

    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.MANUAL,
    )

    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.NOT_CONFIGURED,
        db_index=True,
    )

    is_enabled = models.BooleanField(default=False)

    authorized_at = models.DateTimeField(
        null=True, blank=True
    )

    expires_at = models.DateTimeField(
        null=True, blank=True
    )

    last_verified_at = models.DateTimeField(
        null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "method"],
                name="octo_unique_account_connection",
            ),
        ]

    def __str__(self):
        return f"{self.account} - {self.method}"


class OctoConnectionCapability(models.Model):

    class Dataset(models.TextChoices):
        ORDERS = "orders", "Orders"
        ORDER_STATUS = "order_status", "Order Status"
        RETURNS = "returns", "Returns"
        RTO = "rto", "RTO"
        SETTLEMENTS = "settlements", "Settlements"
        INVENTORY = "inventory", "Inventory"
        CATALOG = "catalog", "Catalog"
        SHIPMENTS = "shipments", "Shipments"
        CLAIMS = "claims", "Claims"

    class Status(models.TextChoices):
        NOT_CONFIGURED = "not_configured", "Not Configured"
        SUPPORTED = "supported", "Supported"
        UNSUPPORTED = "unsupported", "Unsupported"
        BLOCKED = "blocked", "Blocked"

    connection = models.ForeignKey(
        OctoMarketplaceConnection,
        on_delete=models.PROTECT,
        related_name="capabilities",
    )

    dataset = models.CharField(
        max_length=24,
        choices=Dataset.choices,
    )

    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.NOT_CONFIGURED,
    )

    is_enabled = models.BooleanField(default=False)

    supports_unattended = models.BooleanField(default=False)

    last_verified_at = models.DateTimeField(
        null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "OCTO connection capabilities"

        constraints = [
            models.UniqueConstraint(
                fields=["connection", "dataset"],
                name="octo_unique_connection_dataset",
            ),
        ]

    def __str__(self):
        return f"{self.connection} - {self.dataset}"


class OctoSyncSchedule(models.Model):

    capability = models.OneToOneField(
        OctoConnectionCapability,
        on_delete=models.PROTECT,
        related_name="sync_schedule",
    )

    is_enabled = models.BooleanField(
        default=False,
        db_index=True,
    )

    interval_seconds = models.PositiveIntegerField(
        default=900,
    )

    max_attempts = models.PositiveSmallIntegerField(
        default=3,
    )

    retry_delay_seconds = models.PositiveIntegerField(
        default=300,
    )

    next_run_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    last_dispatched_at = models.DateTimeField(
        null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["is_enabled", "next_run_at"],
                name="octo_schedule_due_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(interval_seconds__gte=60),
                name="octo_schedule_min_interval",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    max_attempts__gte=1,
                    max_attempts__lte=10,
                ),
                name="octo_schedule_attempt_range",
            ),
            models.CheckConstraint(
                condition=models.Q(retry_delay_seconds__gte=60),
                name="octo_schedule_min_retry",
            ),
        ]

    def __str__(self):
        return f"{self.capability} - {self.interval_seconds}s"


# ============================================================
# OCTO PERSISTENT SYNC ENGINE
# ============================================================

import uuid as _octo_uuid
from django.conf import settings as _octo_settings


class OctoSyncRun(models.Model):

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        RETRY_WAIT = "retry_wait", "Retry Waiting"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    class Trigger(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        MANUAL = "manual", "Manual"
        RETRY = "retry", "Retry"
        BACKFILL = "backfill", "Historical Backfill"

    run_id = models.UUIDField(
        default=_octo_uuid.uuid4,
        unique=True,
        editable=False,
    )

    capability = models.ForeignKey(
        OctoConnectionCapability,
        on_delete=models.PROTECT,
        related_name="sync_runs",
    )

    trigger = models.CharField(
        max_length=20,
        choices=Trigger.choices,
        default=Trigger.MANUAL,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )

    idempotency_key = models.CharField(
        max_length=64,
        unique=True,
    )

    celery_task_id = models.CharField(
        max_length=255,
        blank=True,
    )

    attempt = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)

    records_received = models.PositiveIntegerField(default=0)
    records_created = models.PositiveIntegerField(default=0)
    records_updated = models.PositiveIntegerField(default=0)
    records_skipped = models.PositiveIntegerField(default=0)
    records_failed = models.PositiveIntegerField(default=0)

    requested_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    retry_at = models.DateTimeField(null=True, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]

        indexes = [
            models.Index(
                fields=["status", "retry_at"],
                name="octo_run_retry_idx",
            ),
            models.Index(
                fields=["capability", "requested_at"],
                name="octo_run_history_idx",
            ),
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["capability"],
                condition=models.Q(
                    status__in=[
                        "queued",
                        "running",
                        "retry_wait",
                    ]
                ),
                name="octo_one_active_capability_run",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    max_attempts__gte=1,
                    max_attempts__lte=10,
                ),
                name="octo_run_attempt_limit",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    attempt__lte=models.F("max_attempts")
                ),
                name="octo_run_attempt_valid",
            ),
        ]

    def __str__(self):
        return f"{self.run_id} - {self.status}"


class OctoSyncCursor(models.Model):

    capability = models.OneToOneField(
        OctoConnectionCapability,
        on_delete=models.PROTECT,
        related_name="sync_cursor",
    )

    watermark_at = models.DateTimeField(
        null=True, blank=True
    )

    last_success_at = models.DateTimeField(
        null=True, blank=True
    )

    version = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return str(self.capability)


class OctoSyncError(models.Model):

    class Category(models.TextChoices):
        AUTHORIZATION = "authorization", "Authorization"
        NETWORK = "network", "Network"
        RATE_LIMIT = "rate_limit", "Rate Limit"
        VALIDATION = "validation", "Validation"
        PROCESSING = "processing", "Processing"
        TIMEOUT = "timeout", "Timeout"
        UNKNOWN = "unknown", "Unknown"

    run = models.ForeignKey(
        OctoSyncRun,
        on_delete=models.PROTECT,
        related_name="errors",
    )

    category = models.CharField(
        max_length=24,
        choices=Category.choices,
        default=Category.UNKNOWN,
    )

    code = models.CharField(max_length=100)

    message = models.CharField(
        max_length=500,
        blank=True,
    )

    attempt = models.PositiveSmallIntegerField(default=0)

    is_retryable = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.category} - {self.code}"


class OctoAuditEvent(models.Model):

    account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="octo_audit_events",
    )

    actor = models.ForeignKey(
        _octo_settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="octo_audit_events",
    )

    event_type = models.CharField(
        max_length=100,
        db_index=True,
    )

    object_type = models.CharField(
        max_length=100,
        blank=True,
    )

    object_id = models.CharField(
        max_length=100,
        blank=True,
    )

    description = models.CharField(
        max_length=500,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["account", "created_at"],
                name="octo_audit_account_idx",
            ),
        ]

    def __str__(self):
        return f"{self.account_id} - {self.event_type}"


# ============================================================
# OCTO ACCOUNT DATASET EXECUTION LOCK
# ============================================================


class OctoSyncLock(models.Model):

    account = models.ForeignKey(
        MarketplaceAccount,
        on_delete=models.PROTECT,
        related_name="octo_sync_locks",
    )

    dataset = models.CharField(
        max_length=24,
        choices=OctoConnectionCapability.Dataset.choices,
    )

    run = models.OneToOneField(
        OctoSyncRun,
        on_delete=models.PROTECT,
        related_name="execution_lock",
    )

    acquired_at = models.DateTimeField(
        auto_now_add=True
    )

    heartbeat_at = models.DateTimeField(
        default=timezone.now
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "dataset"],
                name="octo_unique_account_dataset_lock",
            ),
        ]

        indexes = [
            models.Index(
                fields=["heartbeat_at"],
                name="octo_lock_heartbeat_idx",
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()

        if self.run_id:
            capability = self.run.capability

            if (
                capability.connection.account_id
                != self.account_id
            ):
                raise ValidationError({
                    "account": "Sync run account mismatch."
                })

            from main.services.octo_sync_engine import lock_dataset

            if lock_dataset(capability.dataset) != self.dataset:
                raise ValidationError({
                    "dataset": "Sync run dataset mismatch."
                })

    def __str__(self):
        return f"{self.account_id} - {self.dataset}"



class OctoSyncReportBinding(models.Model):
    """
    Persistent association between a synchronization
    job and an explicitly selected archived report.
    """

    run = models.OneToOneField(
        "OctoSyncRun",
        on_delete=models.PROTECT,
        related_name="report_binding",
    )

    import_batch = models.ForeignKey(
        "MarketplaceImportBatch",
        on_delete=models.PROTECT,
        related_name="sync_report_bindings",
    )

    file_checksum = models.CharField(
        max_length=64,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()

        if not self.run_id or not self.import_batch_id:
            return

        capability = self.run.capability
        account = capability.connection.account
        batch = self.import_batch

        if account.pk != batch.marketplace_account_id:
            raise ValidationError(
                "Report and synchronization account mismatch."
            )

        if capability.dataset != "orders":
            raise ValidationError(
                "Report binding currently supports orders only."
            )

        if batch.report_type != "orders":
            raise ValidationError(
                "Unsupported report type."
            )

        if batch.status != "completed":
            raise ValidationError(
                "Report import is incomplete."
            )

        if (
            not self.file_checksum
            or self.file_checksum != batch.file_checksum
        ):
            raise ValidationError(
                "Report checksum mismatch."
            )

    def __str__(self):
        return (
            f"Sync {self.run_id} / "
            f"Report {self.import_batch_id}"
        )
