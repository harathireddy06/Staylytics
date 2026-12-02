"""Generate a diverse, balanced 240-complaint hospitality dataset for StayLytics."""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import DATA_DIR
from app.services.assignment_service import DEFAULT_DEPARTMENT_BY_CATEGORY
from app.utils.helpers import extract_floor_from_room, mask_guest_name

# Each entry: (category, subcategory, urgency, sentiment, description, resolved_hours_or_none)
CURATED_EXAMPLES = [
    # --- Maintenance: HVAC / Air Conditioning ---
    ("Maintenance", "HVAC / Air Conditioning", "High", "Frustrated", "The AC unit has been running for two hours and the room is still 28 degrees.", 2.2),
    ("Maintenance", "HVAC / Air Conditioning", "High", "Negative", "Air conditioning vents are pushing warm humid air into the bedroom.", 1.8),
    ("Maintenance", "HVAC / Air Conditioning", "Critical", "Frustrated", "Thermostat screen is dead and the room is suffocatingly hot with no airflow.", 0.9),
    ("Maintenance", "HVAC / Air Conditioning", "Medium", "Negative", "AC fan rattles intermittently at night and cools slower than expected.", 3.5),
    ("Maintenance", "HVAC / Air Conditioning", "High", "Frustrated", "Water is dripping from the ceiling AC grille onto the luggage rack.", 1.5),
    ("Maintenance", "HVAC / Air Conditioning", "Low", "Neutral", "Could someone check the AC temperature sensor? It feels slightly cooler than the display.", 2.8),
    ("Maintenance", "HVAC / Air Conditioning", "High", "Negative", "Cooling stopped completely after midnight and the window cannot be opened.", None),
    ("Maintenance", "HVAC / Air Conditioning", "Medium", "Negative", "Heater in the room won't turn off despite setting the wall dial to off.", 3.0),
    ("Maintenance", "HVAC / Air Conditioning", "Critical", "Frustrated", "Burning electrical smell coming from the air conditioner compressor.", 0.6),
    ("Maintenance", "HVAC / Air Conditioning", "High", "Frustrated", "Bedroom feels like a sauna because the chiller valve seems stuck closed.", None),

    # --- Maintenance: Plumbing & Water Supply ---
    ("Maintenance", "Plumbing & Water Supply", "High", "Frustrated", "There is zero hot water in the shower this morning, only freezing cold water.", 1.4),
    ("Maintenance", "Plumbing & Water Supply", "Medium", "Negative", "Bathroom washbasin drains very slowly and leaves standing soapy water.", 3.2),
    ("Maintenance", "Plumbing & Water Supply", "Critical", "Frustrated", "Pipe under the bathroom vanity burst and water is spreading across the tiles.", 0.7),
    ("Maintenance", "Plumbing & Water Supply", "Medium", "Negative", "Toilet flush button sticks down and water keeps running continuously.", 2.6),
    ("Maintenance", "Plumbing & Water Supply", "High", "Negative", "Shower pressure suddenly dropped to a weak trickle mid-rinse.", 1.9),
    ("Maintenance", "Plumbing & Water Supply", "Low", "Neutral", "Bathroom faucet drips slowly once every few seconds.", 4.5),
    ("Maintenance", "Plumbing & Water Supply", "High", "Frustrated", "Brownish murky water came out of the bathtub tap when we turned it on.", None),
    ("Maintenance", "Plumbing & Water Supply", "Medium", "Negative", "Shower hose is leaking at the handle joint and spraying the mirror.", 2.9),
    ("Maintenance", "Plumbing & Water Supply", "Critical", "Frustrated", "Bathroom floor drain is backing up with foul-smelling water.", 0.8),
    ("Maintenance", "Plumbing & Water Supply", "Low", "Positive", "Thank you for fixing the sink earlier, though the hot tap handle is still a bit loose.", 3.8),

    # --- Maintenance: Electrical & Room Fixtures ---
    ("Maintenance", "Electrical & Room Fixtures", "Medium", "Negative", "Two bedside power outlets have no electricity so our phones won't charge.", 2.4),
    ("Maintenance", "Electrical & Room Fixtures", "High", "Frustrated", "Main ceiling lights keep flickering uncontrollably every few minutes.", 1.3),
    ("Maintenance", "Electrical & Room Fixtures", "Critical", "Frustrated", "Sparks came out of the wall socket near the kettle when plugging it in.", 0.5),
    ("Maintenance", "Electrical & Room Fixtures", "Low", "Neutral", "TV remote batteries appear weak and channel buttons rarely respond.", 1.2),
    ("Maintenance", "Electrical & Room Fixtures", "Medium", "Negative", "Blackout motorized blinds are jammed halfway up and won't close.", 3.6),
    ("Maintenance", "Electrical & Room Fixtures", "High", "Negative", "Television screen stays black with audio only after turning it on.", None),
    ("Maintenance", "Electrical & Room Fixtures", "Low", "Neutral", "Desk lamp bulb burned out and needs a quick replacement.", 1.5),
    ("Maintenance", "Electrical & Room Fixtures", "High", "Frustrated", "Elevator near the east wing stalled briefly between floors and shook.", 0.9),
    ("Maintenance", "Electrical & Room Fixtures", "Medium", "Negative", "Hairdryer in the bathroom overheats and shuts off after 20 seconds.", 2.1),
    ("Maintenance", "Electrical & Room Fixtures", "Low", "Positive", "Loved the room view, just wanted to mention the wardrobe hinge squeaks.", 4.2),

    # --- Housekeeping: Linen & Room Cleanliness ---
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Found dark stains on the duvet cover and stray hairs on the pillows.", 0.9),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Bath towels smelled damp and had frayed dirty edges.", 1.6),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Previous guest's takeout box and empty bottles were still in the bin.", 1.1),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Thick layer of dust on the headboard, TV stand, and window sill.", 2.2),
    ("Housekeeping", "Linen & Room Cleanliness", "Critical", "Frustrated", "Found two bedbugs or insect bites after sleeping on the mattress.", 0.6),
    ("Housekeeping", "Linen & Room Cleanliness", "Low", "Neutral", "Could housekeeping bring two extra fresh bath towels and bathmats?", 0.8),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Housekeeping skipped servicing our suite even though the sign was out.", 1.8),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Carpet near the sofa has sticky spilled juice and a strong sour odor.", None),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Bathroom mirror had toothpaste splatters and hair in the shower drain.", 1.4),
    ("Housekeeping", "Linen & Room Cleanliness", "Low", "Positive", "Room looks great overall, just missing a fresh box of facial tissues.", 0.7),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Pillowcases look wrinkled and unwashed as if the bed was just re-tucked.", 0.95),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Coffee mugs in the minibar tray had lipstick marks on the rim.", 1.2),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Negative", "Bathroom floor tiles feel greasy and unmopped around the toilet.", None),
    ("Housekeeping", "Linen & Room Cleanliness", "Low", "Neutral", "Please replenish the shower gel and shampoo bottles during evening turndown.", 1.1),
    ("Housekeeping", "Linen & Room Cleanliness", "Critical", "Frustrated", "Broken glass shards from a previous guest were found under the nightstand.", 0.4),

    # --- Food and Beverage: Dining Quality & Dietary Accuracy ---
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Scrambled eggs and hashbrowns at the morning buffet were lukewarm.", 1.3),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Grilled chicken breast served at dinner was pink and undercooked inside.", 0.8),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Critical", "Frustrated", "Requested nut-free dessert due to severe allergy but found crushed almonds on top.", 0.5),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Restaurant coffee machine dispensed watery bitter espresso.", 1.5),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Critical", "Frustrated", "Strict vegetarian pasta dish arrived with bacon pieces mixed in the sauce.", 0.6),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Neutral", "Buffet ran out of oat milk and gluten-free toast by 8:30 AM.", 1.1),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Seafood platter smelled fishy and stale, making me worried about food safety.", 0.7),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Croissants and pastries at breakfast tasted stale as if left from yesterday.", 1.7),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Positive", "Service at the terrace bar was friendly, though my mocktail was overly sweet.", 0.9),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Negative", "Ordered medium-rare steak and received a burnt overcooked piece.", None),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Soup at the lunch buffet had a thick skin on top because burners were off.", 1.2),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Found a strand of hair baked into the garlic bread at dinner.", 0.6),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Neutral", "Tea water urn at breakfast was barely warm rather than boiling.", 0.8),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Frustrated", "Waited 35 minutes at the restaurant table before anyone took our drink order.", 1.4),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Positive", "Great breakfast spread today, just suggest labeling vegan items more clearly.", 1.9),

    # --- Room Service: In-Room Dining Delay & Accuracy ---
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Room service dinner took 70 minutes to reach our door and arrived ice cold.", 0.9),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "In-room dining tray arrived without forks, napkins, or salt and pepper.", 0.6),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Called the room service extension four times over 20 minutes with zero answer.", None),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "Ordered club sandwich via room service and got a cold burger instead.", 0.8),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Negative", "Breakfast tray promised in 25 minutes showed up an hour late after I left for a meeting.", 1.1),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Low", "Neutral", "Could someone pick up the used room service trolley sitting outside our door?", 0.5),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Critical", "Frustrated", "Ordered allergen-free kids meal to the room and it came with peanut sauce.", 0.4),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "Room service iced latte arrived completely melted and spilled on the tray liner.", 0.7),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Late-night room service order was cancelled silently without calling our room.", None),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Low", "Positive", "Delivery was polite, just forgot the extra side of ketchup requested on the app.", 0.4),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Waited 55 minutes for room service soup and garlic bread and both were soggy.", 0.85),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "Room service bill included a tray fee even though the menu said waived for suites.", 1.3),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Frustrated", "In-room dining delivered only one meal when we ordered and paid for two.", 0.75),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Low", "Neutral", "Need fresh ice bucket and two glasses delivered to the room please.", 0.45),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Negative", "Room service pizza arrived upside down in the box after a 50-minute wait.", 0.9),

    # --- Staff Behavior: Staff Conduct & Professionalism ---
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Front desk clerk rolled his eyes and gave a sarcastic reply when I asked for a receipt.", 1.2),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Critical", "Frustrated", "Housekeeping attendant unlocked and walked straight into our room without knocking.", 0.5),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Negative", "Bellboy demanded a cash tip rudely and sighed when I said I had no small bills.", 1.4),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Receptionist continued chatting on a personal call while leaving me standing at the counter.", 1.8),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Waiter at breakfast snapped at my elderly mother for asking about decaf coffee.", 0.9),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Critical", "Frustrated", "Maintenance worker entered despite the Do Not Disturb sign hanging on the handle.", 0.6),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Night shift agent was curt and unhelpful when we asked for extra blankets.", 2.1),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Concierge spoke dismissively and refused to help arrange an early airport taxi.", None),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Low", "Neutral", "Staff seemed overwhelmed at checkout and forgot to greet guests politely.", 2.5),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Negative", "Poolside attendant argued loudly with guests over towel allocation.", 1.1),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Critical", "Frustrated", "A staff member spoke aggressively and threatened to cancel our booking over a minor question.", 0.7),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Valet staff threw our suitcase carelessly onto the luggage cart.", 1.6),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Low", "Positive", "Most staff are wonderful, though one trainee at reception seemed impatient today.", 2.0),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Room attendant ignored our privacy latch and pushed the door open while we were changing.", None),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Front desk agent laughed with a colleague after mispronouncing our name repeatedly.", 1.5),

    # --- Security: Access Control, Locks & Safety ---
    ("Security", "Access Control, Locks & Safety", "High", "Frustrated", "Both room keycards deactivated randomly and left us stranded outside in the hallway.", 0.4),
    ("Security", "Access Control, Locks & Safety", "Critical", "Frustrated", "Deadbolt and main door latch fail to catch so anyone can push the door open.", 0.5),
    ("Security", "Access Control, Locks & Safety", "High", "Negative", "Guests were shouting and slamming doors in the corridor at 2 AM.", 0.35),
    ("Security", "Access Control, Locks & Safety", "Critical", "Frustrated", "My smartwatch went missing from the desk while we were out at breakfast.", 0.8),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "In-room digital safe keypad is jammed and won't accept our PIN to open.", 0.7),
    ("Security", "Access Control, Locks & Safety", "High", "Frustrated", "Emergency stairwell exit door on our floor has a broken alarm and stays propped open.", 0.6),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Keycard reader on the room door flashes red five times before unlocking.", 0.9),
    ("Security", "Access Control, Locks & Safety", "Critical", "Frustrated", "Unknown person knocked aggressively and tried turning our door handle at 1:30 AM.", 0.3),
    ("Security", "Access Control, Locks & Safety", "Low", "Neutral", "Parking garage lighting near elevator B feels dim late at night.", 2.4),
    ("Security", "Access Control, Locks & Safety", "High", "Negative", "Balcony sliding glass door lock is broken and doesn't secure properly.", None),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Loud music and party noise coming from the adjoining suite past midnight.", 0.45),
    ("Security", "Access Control, Locks & Safety", "Critical", "Frustrated", "Strong smell of cigarette or marijuana smoke drifting into our non-smoking corridor.", 0.5),
    ("Security", "Access Control, Locks & Safety", "Low", "Neutral", "Could security verify whether a black umbrella was turned in at lost and found?", 1.1),
    ("Security", "Access Control, Locks & Safety", "High", "Frustrated", "Peephole cover on our entrance door is missing and loose.", 0.85),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Keycard stopped working after housekeeping visit and we had to walk back to lobby.", 0.5),

    # --- Front Office: Check-in, Billing & Reception ---
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Check-in queue took 45 minutes even though I completed online pre-arrival.", 1.1),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Credit card was charged twice for the security deposit upon arrival.", 1.6),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Assigned us an occupied room and we walked in on another guest's luggage.", 0.4),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Final checkout invoice still shows erroneous spa and minibar charges.", 1.2),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Neutral", "Could reception email a GST-compliant company invoice for my stay?", 0.9),
    ("Front Office", "Check-in, Billing & Reception", "High", "Negative", "Booked a king bed suite weeks ago but was downgraded to twin beds at check-in.", None),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Front desk phone extension rings indefinitely without anyone picking up.", 1.4),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Positive", "Check-in was smooth overall, just need late checkout confirmed until 1 PM.", 0.6),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Frustrated", "Loyalty points were not applied to my reservation despite showing membership ID.", 1.8),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Airport pickup shuttle I confirmed at booking never arrived at the terminal.", 0.9),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Receipt totals on the folio don't match my booking confirmation rate.", 1.3),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Neutral", "Please update the billing name on my reservation folio before tomorrow morning.", 0.7),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Room wasn't ready until 5 PM despite standard 2 PM check-in guarantee.", 1.5),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Front desk forgot to pass along my wake-up call request this morning.", 1.0),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Positive", "Great stay! Just requesting an emailed copy of the itemized checkout receipt.", 0.5),

    # --- Other: Wi-Fi, Amenities & General Requests ---
    ("Other", "Wi-Fi & Connectivity", "Medium", "Negative", "Hotel Wi-Fi drops every ten minutes during Zoom calls and asks to re-login.", 1.8),
    ("Other", "Wi-Fi & Connectivity", "High", "Frustrated", "Zero internet signal inside the room so I cannot join my client presentation.", 1.1),
    ("Other", "Wi-Fi & Connectivity", "Low", "Neutral", "Could you share the conference room Wi-Fi password for today?", 0.4),
    ("Other", "Wi-Fi & Connectivity", "Medium", "Negative", "Smart TV screen mirroring and hotel Wi-Fi portal won't authenticate.", 2.2),
    ("Other", "Wi-Fi & Connectivity", "High", "Frustrated", "Upload speed on the premium paid Wi-Fi tier is under 1 Mbps.", None),
    ("Other", "Amenities & Facility Requests", "Low", "Neutral", "Could we request an ergonomic desk chair or extra monitor cable if available?", 2.5),
    ("Other", "Amenities & Facility Requests", "Medium", "Negative", "Two treadmills in the fitness center are out of order and water cooler is empty.", 2.9),
    ("Other", "Amenities & Facility Requests", "Low", "Positive", "Wonderful spa ambiance, though the steam room seemed slightly cool today.", 2.1),
    ("Other", "Amenities & Facility Requests", "Medium", "Negative", "Swimming pool water looks cloudy and poolside loungers were not wiped down.", 2.7),
    ("Other", "Amenities & Facility Requests", "Low", "Neutral", "Looking for a universal travel power adapter to borrow for tonight.", 0.6),
    ("Other", "Amenities & Facility Requests", "Medium", "Negative", "Business center printer is jammed and out of paper before my flight.", 1.2),
    ("Other", "Amenities & Facility Requests", "Low", "Positive", "Everything has been lovely! Just suggesting adding a mirror near the hallway.", 3.4),
    ("Other", "Wi-Fi & Connectivity", "Medium", "Frustrated", "Paid for high-speed executive internet upgrade and connection keeps timing out.", 1.5),
    ("Other", "Amenities & Facility Requests", "Critical", "Frustrated", "Swimming pool deck tiles are flooded and extremely slippery with no warning sign.", 0.5),
    ("Other", "Amenities & Facility Requests", "Low", "Neutral", "Can we store two suitcases with concierge after checkout until 6 PM?", 0.3),

    # --- Additional varied realistic examples to reach ~240+ total ---
    ("Maintenance", "HVAC / Air Conditioning", "High", "Negative", "Ventilation fan in the suite blows warm air nonstop even at minimum temp.", 1.9),
    ("Maintenance", "HVAC / Air Conditioning", "Medium", "Negative", "Air conditioner makes a loud humming vibration whenever the compressor starts.", 3.1),
    ("Maintenance", "Plumbing & Water Supply", "High", "Frustrated", "Toilet is completely clogged and threatening to overflow.", 0.8),
    ("Maintenance", "Electrical & Room Fixtures", "Medium", "Negative", "USB charging ports next to the bed are dead and loose.", 2.5),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Found yellow stains on the mattress protector when changing sheets.", 1.0),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Curtains have dust buildup and dead insects along the windowsill.", 2.4),
    ("Housekeeping", "Linen & Room Cleanliness", "Low", "Neutral", "Need an extra feather-free hypoallergenic pillow delivered to our room.", 0.9),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Orange juice at breakfast tasted fermented and warm.", 1.1),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Buffet utensils were mixed between meat and vegan trays.", 0.7),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Positive", "Loved the omelette station, though the toaster is taking too long.", 1.5),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Breakfast ordered for 7:30 AM arrived at 8:35 AM with cold toast.", 1.0),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "Room service forgot the milk and sugar packets with the pot of tea.", 0.5),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Low", "Neutral", "Please collect the empty breakfast plates left outside room door.", 0.6),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Reception staff refused to listen and talked over me when explaining my bill.", 1.3),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Restaurant host seemed irritated when we asked for a quieter booth.", 1.7),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Low", "Positive", "Bell desk was helpful, though one staff member made an inappropriate joke.", 2.2),
    ("Security", "Access Control, Locks & Safety", "High", "Frustrated", "Side entrance gate from the street is unlocked without any security guard.", 0.6),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Corridor smoke detector has been beeping every 30 seconds since evening.", 0.9),
    ("Security", "Access Control, Locks & Safety", "Low", "Neutral", "Can security escort me to the far end of the parking lot late tonight?", 0.4),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Front desk lost my passport scan and asked me to queue again at midnight.", 0.8),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Early check-in fee was billed twice on my final statement.", 1.4),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Neutral", "Need help printing my boarding pass at the reception desk.", 0.3),
    ("Other", "Wi-Fi & Connectivity", "Medium", "Negative", "Wi-Fi signal strength is one bar in the corner bedroom and keeps dropping.", 2.0),
    ("Other", "Amenities & Facility Requests", "Low", "Positive", "Enjoying the gym, just flagging that sanitizing wipes dispenser is empty.", 1.2),

    # Additional 65 varied samples across all categories to ensure strong balanced coverage
    ("Maintenance", "HVAC / Air Conditioning", "High", "Frustrated", "Room feels hot and muggy; AC remote shows 16C yet warm air comes out.", 1.7),
    ("Maintenance", "HVAC / Air Conditioning", "Critical", "Frustrated", "AC unit tripped the room circuit breaker twice and shut off all outlets.", 0.7),
    ("Maintenance", "Plumbing & Water Supply", "High", "Negative", "Bathroom sink pipe is leaking onto the bathmat underneath.", 1.3),
    ("Maintenance", "Plumbing & Water Supply", "Medium", "Negative", "Bathtub stopper is stuck closed so water won't drain after bathing.", 2.8),
    ("Maintenance", "Electrical & Room Fixtures", "Medium", "Negative", "Bathroom exhaust fan makes a screeching sound whenever switched on.", 3.0),
    ("Maintenance", "Electrical & Room Fixtures", "High", "Frustrated", "Room thermostat backlight stays blindingly bright all night and won't dim.", 1.8),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Strong cigarette smoke odor in the curtains of our supposedly smoke-free room.", 1.1),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Bathrobe inside the closet had makeup stains on the collar.", 1.5),
    ("Housekeeping", "Linen & Room Cleanliness", "Low", "Neutral", "Could we get fresh bed linens changed a day early please?", 1.3),
    ("Housekeeping", "Linen & Room Cleanliness", "Critical", "Frustrated", "Found mold patches inside the shower corner and behind the sink.", 0.9),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Fried rice at dinner was excessively oily and lukewarm.", 1.2),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Milk at the cereal counter tasted sour and spoiled.", 0.6),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Critical", "Frustrated", "Ordered gluten-free bread for celiac disease and got regular wheat toast.", 0.5),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Positive", "Dinner flavors were wonderful, only the soup bowls were chipped at the rim.", 1.0),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Room service took 60 minutes to bring plain soup and forgot the bread.", 0.8),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "In-room dining burger arrived soggy because fries steamed in a closed box.", 0.9),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Low", "Neutral", "Requesting hot water kettle refill and extra tea bags via room service.", 0.5),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Critical", "Frustrated", "Room service meal caused sudden food sickness with lukewarm seafood.", 0.4),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Duty staff spoke condescendingly when I reported noisy neighbors.", 1.1),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Barista ignored my order twice while chatting with coworkers.", 1.5),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Low", "Neutral", "Housekeeper seemed rushed and left cleaning spray bottle on our desk.", 1.2),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Critical", "Frustrated", "Front desk staff shouted at a guest in the lobby over a deposit issue.", 0.6),
    ("Security", "Access Control, Locks & Safety", "Critical", "Frustrated", "Main room door won't latch closed automatically unless pushed with force.", 0.5),
    ("Security", "Access Control, Locks & Safety", "High", "Frustrated", "Unidentified guest tried entering with a misprogrammed keycard that opened our door!", 0.4),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Strobe light in hallway ceiling kept flashing near our door.", 1.2),
    ("Security", "Access Control, Locks & Safety", "Low", "Positive", "Security patrol was prompt, just suggesting better lighting near the rear gate.", 2.1),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Reservation was marked cancelled in error even though I prepaid online.", 0.9),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Exchange rate applied to my foreign card refund at front desk was incorrect.", 1.7),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Neutral", "Can front office split our room invoice between two company cards?", 0.8),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Positive", "Smooth express checkout, please just resend the PDF invoice without taxes truncated.", 0.6),
    ("Other", "Wi-Fi & Connectivity", "High", "Frustrated", "Conference Wi-Fi authentication page fails with SSL error on laptops.", 1.1),
    ("Other", "Wi-Fi & Connectivity", "Low", "Neutral", "How do I connect my tablet to the smart TV cast network?", 0.5),
    ("Other", "Amenities & Facility Requests", "Medium", "Negative", "Sauna temperature stayed lukewarm for an hour after turning it on.", 2.3),
    ("Other", "Amenities & Facility Requests", "Low", "Positive", "Great kids playroom, just noting one puzzle box has broken edges.", 2.6),
    ("Other", "Amenities & Facility Requests", "High", "Frustrated", "Air quality in the basement gym feels stuffy with no ventilation.", 1.9),

    # Final batch to reach 240+ balanced samples
    ("Maintenance", "HVAC / Air Conditioning", "Low", "Positive", "Room is comfortable, just a faint whistle from the AC vent louvers.", 3.5),
    ("Maintenance", "Plumbing & Water Supply", "Critical", "Frustrated", "Hot water valve is stuck boiling hot and scalded my hand slightly.", 0.4),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Negative", "Blanket inside the wardrobe smelled musty and damp.", 1.3),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Negative", "Breakfast bacon and sausages were cold and rubbery under heat lamps.", 1.1),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "Ordered room service breakfast for 2 guests and only received 1 juice.", 0.7),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Frustrated", "Spa receptionist was rude and rolled her eyes about rescheduling.", 1.0),
    ("Security", "Access Control, Locks & Safety", "High", "Negative", "Corridor guests playing loud portable speaker music at 1 AM.", 0.4),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Double billed for the entire 3-night stay on checkout morning.", 1.2),
    ("Other", "Wi-Fi & Connectivity", "Medium", "Negative", "Guest Wi-Fi bandwidth throttles video meetings after 15 minutes.", 1.6),
    ("Maintenance", "Electrical & Room Fixtures", "Critical", "Frustrated", "Smoke detector hanging loose by wires from the bedroom ceiling.", 0.5),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Bathmat was missing and floor was wet from cleaning.", 1.0),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Low", "Neutral", "Could the restaurant offer dairy-free butter at the bread station?", 1.8),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Room service took 75 minutes for two sandwiches and fries were cold.", 0.9),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Low", "Positive", "Concierge was polite overall, though bell desk seemed disorganized.", 2.0),
    ("Security", "Access Control, Locks & Safety", "Critical", "Frustrated", "Found the ground-floor window lock broken so anyone could slide it open.", 0.5),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Reception forgot to activate breakfast vouchers on our room key.", 0.7),
    ("Other", "Amenities & Facility Requests", "Medium", "Negative", "Pool towel rack was completely empty all afternoon.", 1.4),
    ("Maintenance", "HVAC / Air Conditioning", "High", "Frustrated", "Air conditioner shut off automatically every 10 minutes with an E4 error.", 1.6),
    ("Housekeeping", "Linen & Room Cleanliness", "High", "Frustrated", "Trash from bathroom sanitary bin had not been emptied before check-in.", 0.8),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Undercooked rice and sour curry served at the buffet dinner.", 0.9),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Low", "Positive", "Food was tasty, just took slightly longer than the 30-minute estimate.", 0.6),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Negative", "Security guard spoke harshly to my visiting colleague at the lobby.", 1.2),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Safe battery is dead and digital lock won't respond.", 0.8),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Neutral", "Requesting airport drop-off cab confirmation from the front desk.", 0.6),
    ("Other", "Wi-Fi & Connectivity", "Low", "Positive", "Wi-Fi works fine in lobby, just weaker near the balcony desk.", 2.1),
    ("Maintenance", "Plumbing & Water Supply", "Medium", "Negative", "Shower curtain rod is sagging and water splashes onto the floor.", 2.5),
    ("Housekeeping", "Linen & Room Cleanliness", "Low", "Positive", "Room smells fresh, just missing cotton swabs and shower cap.", 0.7),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Coffee thermos at conference break was lukewarm and stale.", 0.9),
    ("Room Service", "In-Room Dining Delay & Accuracy", "High", "Frustrated", "Room service order marked delivered on TV app yet nothing arrived.", 0.6),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Medium", "Negative", "Housekeeping staff talked loudly on speakerphone outside our door at 7 AM.", 1.1),
    ("Security", "Access Control, Locks & Safety", "Low", "Neutral", "Checking if CCTV covers the bicycle rack near the main entrance.", 1.5),
    ("Front Office", "Check-in, Billing & Reception", "High", "Frustrated", "Still waiting for security deposit refund 5 days after checkout.", 1.8),
    ("Other", "Amenities & Facility Requests", "Critical", "Frustrated", "Gym cable machine snapped mid-exercise and almost caused an injury.", 0.4),
    ("Maintenance", "Electrical & Room Fixtures", "High", "Negative", "Room telephone has no dial tone so we cannot reach reception.", 1.2),
    ("Housekeeping", "Linen & Room Cleanliness", "Critical", "Frustrated", "Used syringe cap found behind the armchair cushion in our room.", 0.3),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "Medium", "Negative", "Restaurant pizza crust was burnt black on the bottom.", 1.1),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Medium", "Negative", "Room service delivered iced tea instead of hot chamomile tea.", 0.5),
    ("Staff Behavior", "Staff Conduct & Professionalism", "Critical", "Frustrated", "Bartender made offensive remarks to guests and refused water.", 0.6),
    ("Security", "Access Control, Locks & Safety", "High", "Frustrated", "Fire exit door alarm kept blaring falsely on Floor 4 for 15 minutes.", 0.5),
    ("Front Office", "Check-in, Billing & Reception", "Medium", "Negative", "Minibar items we never touched appeared on our express checkout bill.", 0.9),
    ("Other", "Wi-Fi & Connectivity", "High", "Frustrated", "DNS errors block VPN access on the hotel guest Wi-Fi.", 1.4),
    ("Maintenance", "HVAC / Air Conditioning", "Medium", "Negative", "Thermostat reads 24C and won't let me lower it below 23C.", 2.0),
    ("Housekeeping", "Linen & Room Cleanliness", "Medium", "Negative", "Visible shoe prints on the white entryway tiles upon arrival.", 1.2),
    ("Food and Beverage", "Dining Quality & Dietary Accuracy", "High", "Frustrated", "Found plastic wrapper piece inside the breakfast omelette.", 0.6),
    ("Room Service", "In-Room Dining Delay & Accuracy", "Critical", "Frustrated", "Baby milk warming request via room service took 55 minutes.", 0.4),
    ("Staff Behavior", "Staff Conduct & Professionalism", "High", "Negative", "Front desk staff hung up abruptly while I was asking about parking.", 1.0),
    ("Security", "Access Control, Locks & Safety", "Medium", "Negative", "Keycard reader light stays blinking amber and fails intermittently.", 0.8),
    ("Front Office", "Check-in, Billing & Reception", "Low", "Positive", "Everything great, just requesting complimentary late checkout if possible.", 0.5),
    ("Other", "Amenities & Facility Requests", "Low", "Neutral", "Could someone top up the lobby infused water dispenser?", 0.5),
]

GUEST_NAMES = [
    "Aarav Mehta", "Priya Nair", "Daniel Brooks", "Sneha Kapoor", "Rohan Verma",
    "Elena Rostova", "Vikram Singh", "Maya Lin", "Lucas Fernandez", "Ananya Joshi",
    "Kabir Malhotra", "Sophia Chen", "Oliver Grant", "Neha Kulkarni", "Ethan Parker",
    "Fatima Zahra", "Arjun Reddy", "Clara Novak", "Marcus Vance", "Isabella Rossi",
    "Siddharth Rao", "Hannah Abbott", "Karan Oberoi", "Chloe Martin", "Devansh Patel",
    "Liam O'Connor", "Zara Al-Mansoor", "Noah Takahashi", "Meera Iyer", "Benjamin Kim",
    "Tara Deshmukh", "Grace Walker", "Rahul Sharma", "Amara Okafor", "Julian Weber",
]

ROOMS_BY_FLOOR = {
    1: ["101", "102", "104", "108", "112", "115"],
    2: ["202", "203", "205", "209", "210", "214", "218"],
    3: ["301", "302", "304", "306", "308", "310", "312", "315", "319"],
    4: ["401", "402", "405", "406", "410", "412", "416"],
    5: ["502", "504", "507", "509", "511", "514"],
    6: ["601", "603", "605", "608", "610"],
}

URGENCY_TO_PRIORITY = {
    "Low": "Normal",
    "Medium": "Elevated",
    "High": "High",
    "Critical": "Immediate",
}


def build_expanded_dataset() -> list[dict]:
    """Combine original 32 sample records with curated expanded records."""
    sample_path = DATA_DIR / "sample_complaints.json"
    existing = []
    if sample_path.exists():
        raw = json.loads(sample_path.read_text(encoding="utf-8"))
        # Keep original 32 hand-crafted records (CMP-SAMPLE-001..032) if present
        existing = [r for r in raw if str(r.get("complaint_id", "")).startswith("CMP-SAMPLE-0")]
        existing = [r for r in existing if int(r["complaint_id"].split("-")[-1]) <= 32]

    rng = random.Random(42)
    base_dt = datetime(2026, 11, 1, 8, 0, 0, tzinfo=timezone.utc)

    records = list(existing)
    next_num = len(records) + 1

    for idx, (cat, subcat, urgency, sentiment, desc, res_hours) in enumerate(CURATED_EXAMPLES):
        cid = f"CMP-SAMPLE-{next_num:03d}"
        next_num += 1

        # Concentrate floor patterns realistically while spanning floors 1-6
        if subcat == "HVAC / Air Conditioning" and idx % 2 == 0:
            floor_num = 3
        elif subcat == "Plumbing & Water Supply" and idx % 2 == 0:
            floor_num = 4
        elif cat == "Housekeeping" and idx % 2 == 0:
            floor_num = 2
        else:
            floor_num = rng.choice([1, 2, 3, 4, 5, 6])

        room = rng.choice(ROOMS_BY_FLOOR[floor_num])
        floor_label = extract_floor_from_room(room)
        guest = rng.choice(GUEST_NAMES)
        dept_cfg = DEFAULT_DEPARTMENT_BY_CATEGORY.get(cat, DEFAULT_DEPARTMENT_BY_CATEGORY["Other"])
        is_urgent = urgency in ("High", "Critical")
        sla_hours = int(dept_cfg["urgent_sla_hours"] if is_urgent else dept_cfg["default_sla_hours"])
        priority = URGENCY_TO_PRIORITY[urgency]

        created_dt = base_dt + timedelta(hours=idx * 3 + rng.randint(0, 2), minutes=rng.randint(0, 55))
        created_iso = created_dt.isoformat().replace("+00:00", "Z")
        assigned_iso = (created_dt + timedelta(minutes=4)).isoformat().replace("+00:00", "Z")

        history = [
            {"status": "Submitted", "timestamp": created_iso, "updated_by": "Guest Portal", "notes": "Complaint submitted"},
            {"status": "Assigned", "timestamp": assigned_iso, "updated_by": "Auto-Router", "notes": f"Assigned to {dept_cfg['department_name']}"},
        ]

        if res_hours is not None:
            in_prog_iso = (created_dt + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
            resolved_dt = created_dt + timedelta(hours=res_hours)
            resolved_iso = resolved_dt.isoformat().replace("+00:00", "Z")
            history.append({"status": "In Progress", "timestamp": in_prog_iso, "updated_by": "Department Staff", "notes": "Working on resolution"})
            history.append({"status": "Resolved", "timestamp": resolved_iso, "updated_by": "Department Supervisor", "notes": "Resolved issue"})
            status_val = "Closed" if idx % 4 == 0 else "Resolved"
            if status_val == "Closed":
                closed_iso = (resolved_dt + timedelta(minutes=30)).isoformat().replace("+00:00", "Z")
                history.append({"status": "Closed", "timestamp": closed_iso, "updated_by": "Duty Manager", "notes": "Verified with guest"})
                updated_iso = closed_iso
            else:
                updated_iso = resolved_iso
        else:
            status_val = rng.choice(["Submitted", "Assigned", "In Progress"])
            if status_val == "In Progress":
                in_prog_iso = (created_dt + timedelta(minutes=20)).isoformat().replace("+00:00", "Z")
                history.append({"status": "In Progress", "timestamp": in_prog_iso, "updated_by": "Department Staff", "notes": "Investigation in progress"})
                updated_iso = in_prog_iso
            else:
                updated_iso = assigned_iso
            resolved_iso = None

        records.append(
            {
                "complaint_id": cid,
                "guest_name": guest,
                "guest_display_name": mask_guest_name(guest),
                "room_number": room,
                "floor": floor_label,
                "description": desc,
                "image_path": None,
                "category": cat,
                "subcategory": subcat,
                "department": dept_cfg["department_name"],
                "department_id": dept_cfg["department_id"],
                "urgency": urgency,
                "sentiment": sentiment,
                "summary": desc[:140],
                "status": status_val,
                "priority": priority,
                "classification_source": "sample_dataset",
                "assignment": {
                    "department_id": dept_cfg["department_id"],
                    "department_name": dept_cfg["department_name"],
                    "priority": priority,
                    "sla_hours": sla_hours,
                    "assigned_at": assigned_iso,
                    "assignment_reason": f"Auto-assigned {cat} category to {dept_cfg['department_name']}",
                    "escalation_required": is_urgent,
                },
                "status_history": history,
                "is_sample_data": True,
                "created_at": created_iso,
                "updated_at": updated_iso,
                "resolved_at": resolved_iso,
            }
        )

    return records


if __name__ == "__main__":
    dataset = build_expanded_dataset()
    out_path = DATA_DIR / "sample_complaints.json"
    out_path.write_text(json.dumps(dataset, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(dataset)} complaints to {out_path}")
