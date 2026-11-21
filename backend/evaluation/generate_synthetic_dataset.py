"""Rebuild the fictional pitch decks and their manually authored labels."""

import json
from datetime import datetime
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.util import Inches

BACKEND_DIR = Path(__file__).resolve().parents[1]
DECK_DIR = BACKEND_DIR / "dataset" / "synthetic_decks"
GROUND_TRUTH_DIR = BACKEND_DIR / "dataset" / "ground_truth"

DATASET = [
    {
        "filename": "korugrow.pdf",
        "title": "KoruGrow | Indoor farming for regional grocers",
        "format": "pdf",
        "slides": [
            {
                "text": (
                    "Company overview: KoruGrow is a fictional indoor-farming "
                    "company founded in 2022.\n"
                    "Problem: Local grocers discard 18% of leafy greens before "
                    "sale, according to our customer interviews.\n"
                    "Product: KoruGrow installs modular hydroponic farms near "
                    "grocery distribution hubs.\n"
                    "Marketing: The freshest greens on the planet."
                )
            },
            {
                "text": (
                    "Management estimates an annual serviceable market of "
                    "$640 million across three metro areas.\n"
                    "Management expects the market to grow 14% annually; the "
                    "forecast period is not stated.\n"
                    "KoruGrow says its farms use 35% less water per kilogram "
                    "than traditional field production."
                )
            },
            {
                "text": (
                    "Customers pay a recurring produce subscription and a "
                    "one-time farm installation fee.\n"
                    "Revenue and grocery locations by fiscal year:"
                ),
                "table": [
                    ["Fiscal year", "Revenue (USD)", "Grocery locations"],
                    ["2024", "$420,000", "18"],
                    ["2025", "$860,000", "46"],
                ],
            },
            {
                "text": (
                    "KoruGrow controllers sample nutrient and temperature "
                    "sensors every 90 seconds and adjust dosing automatically.\n"
                    "The farm software is licensed per site."
                )
            },
            {
                "text": (
                    "Founder Maya Chen studied agronomy at fictional North "
                    "Coast Institute.\n"
                    "CTO Elias Venn has built two agricultural robotics "
                    "prototypes.\n"
                    "KoruGrow is the only truly frictionless farm for tomorrow."
                )
            },
        ],
        "claims": [
            ("KoruGrow was founded in 2022.", "other", "founded in 2022", 1),
            (
                "Local grocers discard 18% of leafy greens before sale, according to company interviews.",
                "other",
                "Local grocers discard 18% of leafy greens before sale, according to our customer interviews.",
                1,
            ),
            (
                "KoruGrow installs modular hydroponic farms near grocery distribution hubs.",
                "technology",
                "KoruGrow installs modular hydroponic farms near grocery distribution hubs.",
                1,
            ),
            (
                "Management estimates an annual serviceable market of $640 million across three metro areas.",
                "market_size",
                "annual serviceable market of $640 million across three metro areas",
                2,
            ),
            (
                "Management expects the market to grow 14% annually.",
                "market_size",
                "market to grow 14% annually",
                2,
            ),
            (
                "KoruGrow says its farms use 35% less water per kilogram than traditional field production.",
                "competition",
                "farms use 35% less water per kilogram than traditional field production",
                2,
            ),
            ("Customers pay a recurring produce subscription.", "business_model", "recurring produce subscription", 3),
            ("Customers pay a one-time farm installation fee.", "business_model", "one-time farm installation fee", 3),
            ("Revenue was $420,000 in fiscal year 2024.", "financials", "$420,000", 3),
            ("Revenue was $860,000 in fiscal year 2025.", "financials", "$860,000", 3),
            ("KoruGrow served 18 grocery locations in 2024.", "traction", "18", 3),
            ("KoruGrow served 46 grocery locations in 2025.", "traction", "46", 3),
            (
                "Controllers sample nutrient and temperature sensors every 90 seconds.",
                "technology",
                "sample nutrient and temperature sensors every 90 seconds",
                4,
            ),
            ("The farm software is licensed per site.", "business_model", "licensed per site", 4),
            (
                "Founder Maya Chen studied agronomy at fictional North Coast Institute.",
                "team",
                "Founder Maya Chen studied agronomy at fictional North Coast Institute.",
                5,
            ),
            (
                "CTO Elias Venn has built two agricultural robotics prototypes.",
                "team",
                "CTO Elias Venn has built two agricultural robotics prototypes.",
                5,
            ),
        ],
    },
    {
        "filename": "pulseharbor.pptx",
        "title": "PulseHarbor | Specialty care coordination",
        "format": "pptx",
        "slides": [
            {
                "text": (
                    "Company overview: PulseHarbor is a fictional care-coordination "
                    "startup founded in 2021.\n"
                    "Problem: Independent clinics say referral follow-up is often "
                    "delayed.\n"
                    "Product: PulseHarbor routes referrals and appointment reminders "
                    "for specialty practices.\n"
                    "Marketing: Care without friction, for everyone."
                )
            },
            {
                "text": (
                    "Management estimates a $310 million annual market among "
                    "independent specialty clinics.\n"
                    "Customers report patients get appointments 12 days sooner; "
                    "the comparison period is not stated.\n"
                    "PulseHarbor competes with manual referral desks and general "
                    "practice-management software."
                )
            },
            {
                "text": (
                    "Revenue and clinic activity reported by the company:"
                ),
                "table": [
                    ["Period", "Revenue (USD)", "Clinics", "Appointments"],
                    ["2024", "$900,000", "16", "4,800"],
                    ["2025", "$1,400,000", "27", "9,600"],
                ],
            },
            {
                "text": (
                    "Triage recommendations use 18 intake fields.\n"
                    "The routing service is hosted in a private cloud environment.\n"
                    "Clinics pay $240 per provider each month."
                )
            },
            {
                "text": (
                    "Patient satisfaction rose 22% since launch; the survey sample "
                    "and dates are not stated.\n"
                    "CEO Dr. Nia Patel is a fictional registered nurse and clinic "
                    "operator.\n"
                    "COO Tomas Iver previously managed operations at two fictional "
                    "care centers."
                )
            },
        ],
        "claims": [
            ("PulseHarbor was founded in 2021.", "other", "founded in 2021", 1),
            (
                "Independent clinics say referral follow-up is often delayed.",
                "traction",
                "Independent clinics say referral follow-up is often delayed.",
                1,
            ),
            (
                "PulseHarbor routes referrals and appointment reminders for specialty practices.",
                "technology",
                "PulseHarbor routes referrals and appointment reminders for specialty practices.",
                1,
            ),
            (
                "Management estimates a $310 million annual market among independent specialty clinics.",
                "market_size",
                "$310 million annual market among independent specialty clinics",
                2,
            ),
            (
                "Customers report patients get appointments 12 days sooner.",
                "traction",
                "patients get appointments 12 days sooner",
                2,
            ),
            ("Revenue was $900,000 in 2024.", "financials", "$900,000", 3),
            ("Revenue was $1,400,000 in 2025.", "financials", "$1,400,000", 3),
            ("PulseHarbor served 27 clinics in 2025.", "traction", "27", 3),
            ("The triage recommendations use 18 intake fields.", "technology", "18 intake fields", 4),
            ("Clinics pay $240 per provider each month.", "business_model", "$240 per provider each month", 4),
            (
                "Patient satisfaction rose 22% since launch.",
                "traction",
                "Patient satisfaction rose 22% since launch",
                5,
            ),
            (
                "CEO Dr. Nia Patel is a registered nurse and clinic operator.",
                "team",
                "CEO Dr. Nia Patel is a fictional registered nurse and clinic operator.",
                5,
            ),
            (
                "COO Tomas Iver previously managed operations at two care centers.",
                "team",
                "COO Tomas Iver previously managed operations at two fictional care centers.",
                5,
            ),
        ],
    },
    {
        "filename": "relayforge.pdf",
        "title": "RelayForge | Routing for regional freight fleets",
        "format": "pdf",
        "slides": [
            {
                "text": (
                    "Company overview: RelayForge is a fictional freight-routing "
                    "software company founded in 2020.\n"
                    "Problem: Regional carriers report empty return trips and "
                    "unpredictable fuel costs.\n"
                    "Product: RelayForge combines dispatch planning with live "
                    "vehicle routing."
                )
            },
            {
                "text": (
                    "Management estimates a $1.8 billion addressable market across "
                    "three western regions.\n"
                    "The market is projected to grow 9% annually; the forecast "
                    "window is not identified.\n"
                    "RelayForge reports 11% lower fuel use per routed mile than "
                    "manual planning."
                )
            },
            {
                "text": (
                    "Quarterly revenue and network volume:"
                ),
                "table": [
                    ["Period", "Revenue (USD)", "Carrier customers", "Shipments"],
                    ["2024 Q4", "$1,100,000", "21", "170,000"],
                    ["2025 Q4", "$1,800,000", "32", "270,000"],
                ],
            },
            {
                "text": (
                    "The routing engine recalculates a route every five minutes "
                    "when new traffic data arrives.\n"
                    "Carriers pay a monthly subscription per active vehicle.\n"
                    "Shipment volume is up 2.4x since adoption; the comparison "
                    "window is unspecified."
                )
            },
            {
                "text": (
                    "Founder Ivo Markel spent six years in fictional regional "
                    "freight operations.\n"
                    "Engineering lead Sana Quill built dispatch tools for three "
                    "fictional carrier cooperatives.\n"
                    "RelayForge makes every mile magically productive."
                )
            },
        ],
        "claims": [
            ("RelayForge was founded in 2020.", "other", "founded in 2020", 1),
            (
                "Regional carriers report empty return trips and unpredictable fuel costs.",
                "other",
                "Regional carriers report empty return trips and unpredictable fuel costs.",
                1,
            ),
            (
                "RelayForge combines dispatch planning with live vehicle routing.",
                "technology",
                "RelayForge combines dispatch planning with live vehicle routing.",
                1,
            ),
            (
                "Management estimates a $1.8 billion addressable market across three western regions.",
                "market_size",
                "$1.8 billion addressable market across three western regions",
                2,
            ),
            ("The market is projected to grow 9% annually.", "market_size", "grow 9% annually", 2),
            (
                "RelayForge reports 11% lower fuel use per routed mile than manual planning.",
                "competition",
                "11% lower fuel use per routed mile than manual planning",
                2,
            ),
            ("Revenue was $1,100,000 in 2024 Q4.", "financials", "$1,100,000", 3),
            ("Revenue was $1,800,000 in 2025 Q4.", "financials", "$1,800,000", 3),
            ("RelayForge had 32 carrier customers in 2025 Q4.", "traction", "32", 3),
            (
                "The routing engine recalculates a route every five minutes when new traffic data arrives.",
                "technology",
                "recalculates a route every five minutes when new traffic data arrives",
                4,
            ),
            (
                "Carriers pay a monthly subscription per active vehicle.",
                "business_model",
                "monthly subscription per active vehicle",
                4,
            ),
            (
                "Shipment volume is up 2.4x since adoption.",
                "traction",
                "Shipment volume is up 2.4x since adoption",
                4,
            ),
            (
                "Founder Ivo Markel spent six years in fictional regional freight operations.",
                "team",
                "Founder Ivo Markel spent six years in fictional regional freight operations.",
                5,
            ),
            (
                "Engineering lead Sana Quill built dispatch tools for three fictional carrier cooperatives.",
                "team",
                "Engineering lead Sana Quill built dispatch tools for three fictional carrier cooperatives.",
                5,
            ),
        ],
    },
    {
        "filename": "lumenledger.pptx",
        "title": "LumenLedger | Cash-flow tools for small businesses",
        "format": "pptx",
        "slides": [
            {
                "text": (
                    "Company overview: LumenLedger is a fictional cash-flow software "
                    "company founded in 2020.\n"
                    "Problem: Small firms often reconcile purchases across several "
                    "spreadsheets.\n"
                    "Product: LumenLedger imports transactions and creates cash-flow "
                    "summaries.\n"
                    "Marketing: The most trusted money view for every founder."
                )
            },
            {
                "text": (
                    "Management estimates a $480 million annual market among "
                    "small businesses in four countries.\n"
                    "Users say the product saves 6.5 hours each month; the survey "
                    "dates and sample are not provided.\n"
                    "Competition includes spreadsheets and bookkeeping products."
                )
            },
            {
                "text": "Revenue and paid accounts:",
                "table": [
                    ["Year", "Revenue (USD)", "Paid accounts"],
                    ["2023", "$280,000", "540"],
                    ["2024", "$670,000", "1,200"],
                ],
            },
            {
                "text": (
                    "The rules engine reconciles 96% of imported receipts "
                    "automatically; the denominator is not stated.\n"
                    "The monthly plan costs $39 plus transaction fees.\n"
                    "Net revenue retention is reported at 118%; the cohort period "
                    "is not stated."
                )
            },
            {
                "text": (
                    "CEO Alia Sen previously ran finance at two fictional "
                    "neighborhood retailers.\n"
                    "Technical co-founder Remy Vale built the initial transaction "
                    "matching engine.\n"
                    "LumenLedger makes bookkeeping feel effortless."
                )
            },
        ],
        "claims": [
            ("LumenLedger was founded in 2020.", "other", "founded in 2020", 1),
            (
                "Small firms often reconcile purchases across several spreadsheets.",
                "other",
                "Small firms often reconcile purchases across several spreadsheets.",
                1,
            ),
            (
                "LumenLedger imports transactions and creates cash-flow summaries.",
                "technology",
                "LumenLedger imports transactions and creates cash-flow summaries.",
                1,
            ),
            (
                "Management estimates a $480 million annual market among small businesses in four countries.",
                "market_size",
                "$480 million annual market among small businesses in four countries",
                2,
            ),
            (
                "Users say the product saves 6.5 hours each month.",
                "traction",
                "saves 6.5 hours each month",
                2,
            ),
            ("Revenue was $280,000 in 2023.", "financials", "$280,000", 3),
            ("Revenue was $670,000 in 2024.", "financials", "$670,000", 3),
            ("LumenLedger had 1,200 paid accounts in 2024.", "traction", "1,200", 3),
            (
                "The rules engine reconciles 96% of imported receipts automatically.",
                "technology",
                "reconciles 96% of imported receipts automatically",
                4,
            ),
            ("The monthly plan costs $39 plus transaction fees.", "business_model", "$39 plus transaction fees", 4),
            (
                "Net revenue retention is reported at 118%.",
                "financials",
                "Net revenue retention is reported at 118%",
                4,
            ),
            (
                "CEO Alia Sen previously ran finance at two fictional neighborhood retailers.",
                "team",
                "CEO Alia Sen previously ran finance at two fictional neighborhood retailers.",
                5,
            ),
            (
                "Technical co-founder Remy Vale built the initial transaction matching engine.",
                "team",
                "Technical co-founder Remy Vale built the initial transaction matching engine.",
                5,
            ),
        ],
    },
    {
        "filename": "cedarstack.pdf",
        "title": "CedarStack | Practice tools for secondary schools",
        "format": "pdf",
        "slides": [
            {
                "text": (
                    "Company overview: CedarStack is a fictional learning software "
                    "startup founded in 2023.\n"
                    "Founder Priya Noll taught mathematics at two fictional secondary schools.\n"
                    "Problem: Teachers report that assigning extra practice can "
                    "take hours each week.\n"
                    "Product: CedarStack creates standards-aligned practice sets "
                    "for secondary-school classes."
                )
            },
            {
                "text": (
                    "Management estimates a $1.2 billion annual market across "
                    "English-language secondary schools.\n"
                    "CedarStack says participating classes complete 23% more "
                    "practice than before adoption; the measurement period is "
                    "not stated.\n"
                    "Competitors include general learning-management systems."
                )
            },
            {
                "text": "Revenue and school adoption:",
                "table": [
                    ["School year", "Revenue (USD)", "Schools", "Learners"],
                    ["2023-24", "$360,000", "14", "3,200"],
                    ["2024-25", "$780,000", "31", "7,400"],
                ],
            },
            {
                "text": (
                    "The practice engine schedules review questions using "
                    "student answer history.\n"
                    "School subscriptions are priced by active learner.\n"
                    "Teachers spend 41% less time preparing practice sets, "
                    "according to an internal survey with no date listed."
                )
            },
            {
                "text": (
                    "Founder Priya Noll taught mathematics at two fictional "
                    "secondary schools.\n"
                    "Product lead Owen Kade designed curriculum tools for a "
                    "fictional district.\n"
                    "CedarStack says students improve by 2.1 grade levels; the "
                    "assessment window is not identified.\n"
                    "Learning that feels like magic."
                )
            },
        ],
        "claims": [
            ("CedarStack was founded in 2023.", "other", "founded in 2023", 1),
            (
                "Teachers report that assigning extra practice can take hours each week.",
                "other",
                "Teachers report that assigning extra practice can take hours each week.",
                1,
            ),
            (
                "CedarStack creates standards-aligned practice sets for secondary-school classes.",
                "technology",
                "CedarStack creates standards-aligned practice sets for secondary-school classes.",
                1,
            ),
            (
                "Management estimates a $1.2 billion annual market across English-language secondary schools.",
                "market_size",
                "$1.2 billion annual market across English-language secondary schools",
                2,
            ),
            (
                "Participating classes complete 23% more practice than before adoption.",
                "traction",
                "participating classes complete 23% more practice than before adoption",
                2,
            ),
            ("Revenue was $360,000 in school year 2023-24.", "financials", "$360,000", 3),
            ("Revenue was $780,000 in school year 2024-25.", "financials", "$780,000", 3),
            ("CedarStack served 31 schools in school year 2024-25.", "traction", "31", 3),
            (
                "The practice engine schedules review questions using student answer history.",
                "technology",
                "schedules review questions using student answer history",
                4,
            ),
            ("School subscriptions are priced by active learner.", "business_model", "priced by active learner", 4),
            (
                "Teachers spend 41% less time preparing practice sets, according to an internal survey.",
                "traction",
                "Teachers spend 41% less time preparing practice sets",
                4,
            ),
            (
                "Founder Priya Noll taught mathematics at two fictional secondary schools.",
                "team",
                "Founder Priya Noll taught mathematics at two fictional secondary schools.",
                5,
            ),
            (
                "Product lead Owen Kade designed curriculum tools for a fictional district.",
                "team",
                "Product lead Owen Kade designed curriculum tools for a fictional district.",
                5,
            ),
            (
                "CedarStack says students improve by 2.1 grade levels.",
                "traction",
                "students improve by 2.1 grade levels",
                5,
            ),
        ],
    },
]


def _create_pdf(deck: dict, output_path: Path) -> None:
    document = pymupdf.open()
    for slide in deck["slides"]:
        page = document.new_page(width=612, height=792)
        page.insert_textbox(
            pymupdf.Rect(48, 48, 564, 455),
            slide["text"],
            fontsize=11,
            lineheight=1.35,
        )
        table = slide.get("table")
        if table:
            row_count = len(table)
            column_count = max(len(row) for row in table)
            left, top = 48, 500
            column_width = 516 / column_count
            row_height = min(36, 250 / row_count)
            for row_index, row in enumerate(table):
                for column_index in range(column_count):
                    x0 = left + column_index * column_width
                    y0 = top + row_index * row_height
                    x1 = x0 + column_width
                    y1 = y0 + row_height
                    page.draw_rect(
                        pymupdf.Rect(x0, y0, x1, y1),
                        color=(0.2, 0.25, 0.3),
                        width=0.7,
                    )
                    value = row[column_index] if column_index < len(row) else ""
                    page.insert_text(
                        (x0 + 7, y0 + row_height * 0.65),
                        value,
                        fontsize=9,
                    )
    document.set_metadata(
        {
            "title": deck["title"],
            "author": "Investment Intelligence Synthetic Dataset",
            "creator": "generate_synthetic_dataset.py",
            "producer": "PyMuPDF",
        }
    )
    document.save(output_path, garbage=4, deflate=True)
    document.close()


def _create_pptx(deck: dict, output_path: Path) -> None:
    presentation = Presentation()
    presentation.core_properties.title = deck["title"]
    presentation.core_properties.author = "Investment Intelligence Synthetic Dataset"
    presentation.core_properties.subject = "Fictional investment due-diligence test deck"
    presentation.core_properties.created = presentation.core_properties.modified = (
        datetime(2025, 1, 1)
    )

    for slide_data in deck["slides"]:
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        textbox = slide.shapes.add_textbox(
            Inches(0.55),
            Inches(0.55),
            Inches(12.2),
            Inches(4.0),
        )
        textbox.text_frame.text = slide_data["text"]

        table_data = slide_data.get("table")
        if table_data:
            row_count = len(table_data)
            column_count = max(len(row) for row in table_data)
            table_shape = slide.shapes.add_table(
                row_count,
                column_count,
                Inches(0.65),
                Inches(4.65),
                Inches(12.0),
                Inches(1.7),
            )
            for row_index, row in enumerate(table_data):
                for column_index in range(column_count):
                    cell = table_shape.table.cell(row_index, column_index)
                    cell.text = row[column_index] if column_index < len(row) else ""

    presentation.save(output_path)


def generate_dataset() -> None:
    DECK_DIR.mkdir(parents=True, exist_ok=True)
    GROUND_TRUTH_DIR.mkdir(parents=True, exist_ok=True)

    for deck in DATASET:
        output_path = DECK_DIR / deck["filename"]
        if deck["format"] == "pdf":
            _create_pdf(deck, output_path)
        else:
            _create_pptx(deck, output_path)

        labels = {
            "document_name": deck["filename"],
            "labeling_note": (
                "Labels represent atomic assertions stated in the fictional deck; "
                "they do not assess whether those assertions are true."
            ),
            "expected_claims": [
                {
                    "claim_text": claim_text,
                    "category": category,
                    "exact_quote": exact_quote,
                    "slide_number": slide_number,
                }
                for claim_text, category, exact_quote, slide_number in deck["claims"]
            ],
        }
        ground_truth_path = GROUND_TRUTH_DIR / f"{Path(deck['filename']).stem}.json"
        ground_truth_path.write_text(
            json.dumps(labels, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    print(f"Generated {len(DATASET)} fictional pitch decks and ground-truth labels.")


if __name__ == "__main__":
    generate_dataset()
