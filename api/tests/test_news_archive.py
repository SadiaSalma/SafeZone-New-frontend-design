"""
Tests for the news archive rules: crime type and place from English link words and Bangla headlines.
No internet and no database needed.
"""
import pytest

from app.modules.news.archive import _slug_words
from app.modules.news.archive_rules import crime_type, find_place
from app.modules.news.extract import PLACE_ALIASES

THANAS = [("Mirpur", "মিরপুর"), ("Pallabi", "পল্লবী"), ("Mohammadpur", "মোহাম্মদপুর"), ("Tejgaon", "তেজগাঁও"),
          ("Badda", "বাড্ডা"), ("Kotwali", "কোতোয়ালী"), ("Uttara", "উত্তরা")]


@pytest.mark.parametrize("text, kind, place", [
    # English link words (as The Daily Star and Dhaka Tribune links give them)
    ("journalist stabbed narail", "assault", ("Narail", "")),
    ("jubo dal leader hacked death cumilla", "murder", ("Cumilla", "")),  # "to" dropped from the link
    ("two children killed boundary wall collapse badda", None, None),  # an accident, not a murder
    ("3 killed in bus crash on dhaka mymensingh highway", None, None),
    ("phone snatched from woman at farmgate", "snatching", ("Dhaka", "Tejgaon")),
    ("rab rescues abducted female dentist pabna 4 arrested", "kidnapping", ("Pabna", "")),
    ("two buses torched in pallabi", "arson", ("Dhaka", "Pallabi")),
    ("schoolboy stabbed to death in bogra", "murder", ("Bogura", "")),  # old spelling -> today's name
    ("thief caught in kotwali chattogram", "theft", ("Chattogram", "")),  # Kotwali here is Chattogram's
    ("robbery in kotwali", "robbery", None),  # Kotwali alone: which city? unknown, so no place
    # Bangla headlines (Prothom Alo): crime type and place come out in English
    ("মিরপুরে ছিনতাইকারীর ছুরিকাঘাতে যুবক আহত", "snatching", ("Dhaka", "Mirpur")),
    ("সিলেটে ইয়াবাসহ দুজন গ্রেপ্তার", "drugs", ("Sylhet", "")),
    ("রাজধানীর পল্লবীতে বাসে আগুন দিয়েছে দুর্বৃত্তরা", "arson", ("Dhaka", "Pallabi")),
    ("চোরাচালানের স্বর্ণ জব্দ চট্টগ্রামে", "smuggling", ("Chattogram", "")),  # not "theft", though it starts with চোর
    ("চোরাই মোটরসাইকেল উদ্ধার বগুড়ায়", "theft", ("Bogura", "")),
    ("আত্মহত্যার চেষ্টা কুমিল্লায়", None, None),  # suicide is not counted as murder
    ("নারায়ণগঞ্জে সড়ক দুর্ঘটনায় দুজন নিহত", None, None),  # a road accident
    ("কলকাতায় খুন হওয়া সাবেক এমপি", "murder", None),  # Kolkata: not a place in Bangladesh
    ("মিরপুরের পৃথক এলাকায় দুটি ককটেল বিস্ফোরণ", "explosives", ("Dhaka", "Mirpur")),  # crude bombs, not arson
    ("উত্তরাতে ছিনতাই", "snatching", ("Dhaka", "Uttara")),
])
def test_crime_type_and_place(text, kind, place):
    found_kind = crime_type(text)
    assert found_kind == kind
    if kind:
        assert find_place(text, THANAS, PLACE_ALIASES) == place


def test_bangla_spelling_variants():
    # "যাত্রাবাড়ীতে" (long ী) must find a thana written "যাত্রাবাড়ি" (short ি)
    assert find_place("যাত্রাবাড়ীতে ছিনতাই", [("Jatrabari", "যাত্রাবাড়ি")], {}) == ("Dhaka", "Jatrabari")


def test_link_words():
    assert _slug_words("https://www.thedailystar.net/news/bangladesh/crime-justice/news/journalist-stabbed-narail-3788716") == "journalist stabbed narail"
    assert _slug_words("https://www.dhakatribune.com/bangladesh/nation/375068/mob-kills-two-robbers-in-shariatpur") == "mob kills two robbers in shariatpur"
