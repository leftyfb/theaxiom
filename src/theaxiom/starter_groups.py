"""Curated starter organization for the packaged source catalog.

Memberships are ordered source IDs, independent of reader or acquisition logic.
Empty groups remain available for future administrator-added sources.
"""

_CATEGORIES = (
    ("emergency-preparedness", "Emergency Preparedness", "fema-ready noaa epa-water cdc red-cross food-safety-power-outage"),
    ("survival-bushcraft", "Survival & Bushcraft", ""),
    ("health-medicine", "Health & Medicine", "hesperian red-cross mdwiki cdc"),
    ("food-agriculture", "Food & Agriculture", "usda-canning-introduction usda-preservation usda-canning-fruit usda-canning-tomatoes usda-canning-vegetables usda-canning-meat usda-canning-pickles usda-canning-jams nchfp-freezing nchfp-drying food-safety-cold-storage food-safety-power-outage usda-extension usda-fooddata-central open-food-facts internet-archive"),
    ("water-sanitation", "Water & Sanitation", "epa-water cdc practical-action"),
    ("science-education", "Science & Education", "kolibri openstax wikibooks wikiversity"),
    ("technology-computing", "Technology & Computing", "stack-exchange linux-docs ifixit"),
    ("engineering-repair", "Engineering & Repair", "ifixit practical-action internet-archive"),
    ("energy-power", "Energy & Power", "food-safety-power-outage"),
    ("communications", "Communications", "amateur-radio hearham"),
    ("maps-navigation", "Maps & Navigation", "openstreetmap-world openstreetmap wikivoyage nps-national-trails nps-yellowstone-grand-teton nps-grand-canyon"),
    ("history-culture", "History & Culture", "wikisource wikiquote wikimedia-commons gutenberg standard-ebooks internet-archive"),
    ("general-reference", "General Reference", "wikipedia-en wiktionary wikiquote wikimedia-commons wikibooks"),
    ("literature-language", "Literature & Language", "gutenberg standard-ebooks wikisource wiktionary wikiquote"),
)

_TAGS = (
    ("first-aid", "First aid", "red-cross hesperian"),
    ("cpr", "CPR", "red-cross"),
    ("water-purification", "Water purification", "epa-water"),
    ("drinking-water", "Drinking water", "epa-water"),
    ("power-outages", "Power outages", "food-safety-power-outage fema-ready"),
    ("solar-power", "Solar power", ""),
    ("batteries", "Batteries", ""),
    ("generators", "Generators", ""),
    ("food-preservation", "Food preservation", "usda-canning-introduction usda-preservation usda-canning-fruit usda-canning-tomatoes usda-canning-vegetables usda-canning-meat usda-canning-pickles usda-canning-jams nchfp-freezing nchfp-drying food-safety-cold-storage food-safety-power-outage"),
    ("canning", "Canning", "usda-canning-introduction usda-preservation usda-canning-fruit usda-canning-tomatoes usda-canning-vegetables usda-canning-meat usda-canning-pickles usda-canning-jams"),
    ("gardening", "Gardening", "usda-extension"),
    ("foraging", "Foraging", ""),
    ("cooking", "Cooking", ""),
    ("fire-starting", "Fire starting", ""),
    ("shelter", "Shelter", ""),
    ("knots", "Knots", ""),
    ("woodworking", "Woodworking", ""),
    ("electronics", "Electronics", ""),
    ("linux", "Linux", "linux-docs stack-exchange"),
    ("networking", "Networking", ""),
    ("amateur-radio", "Amateur radio", "amateur-radio hearham"),
    ("navigation", "Navigation", "openstreetmap-world openstreetmap wikivoyage nps-national-trails nps-yellowstone-grand-teton nps-grand-canyon"),
    ("weather", "Weather", "noaa"),
    ("winter", "Winter", ""),
    ("floods", "Floods", ""),
    ("hurricanes", "Hurricanes", ""),
    ("earthquakes", "Earthquakes", ""),
    ("evacuation", "Evacuation", "fema-ready"),
    ("bug-in", "Bug-in", ""),
    ("bug-out", "Bug-out", ""),
    ("beginner", "Beginner", "nchfp-freezing nchfp-drying"),
    ("advanced", "Advanced", ""),
    ("field-manual", "Field manual", ""),
    ("quick-reference", "Quick reference", "food-safety-cold-storage food-safety-power-outage epa-water cdc"),
    ("step-by-step", "Step-by-step", "ifixit usda-preservation usda-canning-fruit usda-canning-tomatoes usda-canning-vegetables usda-canning-meat usda-canning-pickles usda-canning-jams nchfp-freezing nchfp-drying"),
    ("health", "Health", "red-cross hesperian mdwiki cdc"),
    ("food-safety", "Food safety", "usda-canning-introduction usda-preservation usda-canning-fruit usda-canning-tomatoes usda-canning-vegetables usda-canning-meat usda-canning-pickles usda-canning-jams nchfp-freezing nchfp-drying food-safety-cold-storage food-safety-power-outage"),
    ("freezing", "Freezing", "nchfp-freezing food-safety-cold-storage food-safety-power-outage"),
    ("drying", "Drying", "nchfp-drying"),
    ("food-storage", "Food storage", "food-safety-cold-storage food-safety-power-outage"),
    ("nutrition", "Nutrition", "usda-fooddata-central open-food-facts"),
    ("fermentation", "Fermentation", "usda-canning-pickles"),
    ("hygiene", "Hygiene", "cdc"),
    ("rainwater", "Rainwater", "practical-action"),
    ("severe-weather", "Severe weather", "noaa"),
    ("emergency-kits", "Emergency kits", "fema-ready"),
    ("fallout", "Fallout", ""),
    ("repeaters", "Repeaters", "hearham"),
    ("radio-regulations", "Radio regulations", "amateur-radio"),
    ("phonetic-alphabet", "Phonetic alphabet", ""),
    ("offline-maps", "Offline maps", "openstreetmap-world openstreetmap nps-national-trails nps-yellowstone-grand-teton nps-grand-canyon"),
    ("travel", "Travel", "wikivoyage nps-national-trails nps-yellowstone-grand-teton nps-grand-canyon"),
    ("encyclopedias", "Encyclopedias", "wikipedia-en mdwiki"),
    ("dictionaries", "Dictionaries", "wiktionary"),
    ("public-domain", "Public domain", "gutenberg standard-ebooks wikisource nps-national-trails nps-yellowstone-grand-teton nps-grand-canyon"),
    ("textbooks", "Textbooks", "wikibooks openstax"),
    ("programming", "Programming", ""),
    ("repair", "Repair", "ifixit"),
    ("farm-mechanics", "Farm mechanics", "internet-archive"),
    ("railroad", "Railroad", ""),
    ("media", "Media", "wikimedia-commons"),
    ("quotations", "Quotations", "wikiquote"),
    ("offline-learning", "Offline learning", "kolibri wikiversity"),
)

_COLLECTIONS = (
    ("food-preservation-safety", "Food Preservation & Safety", "usda-canning-introduction usda-preservation usda-canning-fruit usda-canning-tomatoes usda-canning-vegetables usda-canning-meat usda-canning-pickles usda-canning-jams nchfp-freezing nchfp-drying food-safety-cold-storage food-safety-power-outage usda-fooddata-central"),
    ("maps", "Maps", "openstreetmap-world openstreetmap nps-national-trails nps-yellowstone-grand-teton nps-grand-canyon"),
    ("wiki-library", "Wiki Library", "wikibooks wikisource wiktionary wikivoyage wikiquote wikiversity wikimedia-commons linux-docs mdwiki"),
    ("emergency-reference", "Emergency Preparedness", "fema-ready noaa epa-water cdc red-cross"),
    ("health-reference", "Health & First Aid", "red-cross hesperian mdwiki cdc"),
    ("radio-reference", "Amateur Radio", "amateur-radio hearham"),
    ("education", "Education", "kolibri openstax wikibooks wikiversity"),
    ("technical-repair", "Technology & Repair", "linux-docs stack-exchange ifixit internet-archive"),
    ("food-growing-nutrition", "Food, Gardening & Nutrition", "usda-extension practical-action usda-fooddata-central open-food-facts"),
    ("books-crafts", "Books & Practical Skills", "standard-ebooks"),
)

DEFAULT_CATEGORIES = tuple((gid, name) for gid, name, _ in _CATEGORIES)
DEFAULT_TAGS = tuple((gid, name) for gid, name, _ in _TAGS)
DEFAULT_COLLECTIONS = tuple((gid, name) for gid, name, _ in _COLLECTIONS)


def default_groups(source_ids=()):
    """Build detached groups, retaining only memberships in the supplied catalog."""
    known = set(source_ids)
    return [dict(kind=kind, group_id=gid, name=name,
                 source_ids=[sid for sid in members.split() if sid in known])
            for kind, specs in (("categories", _CATEGORIES), ("tags", _TAGS),
                                ("collections", _COLLECTIONS))
            for gid, name, members in specs]
