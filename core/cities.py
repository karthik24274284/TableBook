"""City names used for owner suggestions (all Andhra Pradesh districts + major towns)."""

ANDHRA_PRADESH_CITIES = [
    "Adoni", "Amalapuram", "Amaravati", "Anakapalli", "Anantapur", "Bapatla",
    "Bhimavaram", "Chirala", "Chittoor", "Dharmavaram", "Eluru", "Gudivada",
    "Guntur", "Hindupur", "Jammalamadugu", "Kadapa", "Kakinada", "Kavali",
    "Kurnool", "Machilipatnam", "Madanapalle", "Mangalagiri", "Markapur",
    "Nandyal", "Narasaraopet", "Nellore", "Ongole", "Paderu", "Palakollu",
    "Parvathipuram", "Proddatur", "Pulivendula", "Puttaparthi", "Rajahmundry",
    "Rayachoti", "Srikakulam", "Srikalahasti", "Tadepalligudem", "Tadipatri",
    "Tanuku", "Tenali", "Tirupati", "Vijayawada", "Visakhapatnam", "Vizianagaram",
]

OTHER_MAJOR_CITIES = [
    "Ahmedabad", "Bengaluru", "Bhopal", "Bhubaneswar", "Chandigarh", "Chennai",
    "Coimbatore", "Delhi", "Hyderabad", "Indore", "Jaipur", "Kochi", "Kolkata",
    "Lucknow", "Ludhiana", "Mumbai", "Nagpur", "Patna", "Pune", "Sonipat", "Surat",
]

CITY_SUGGESTIONS = ANDHRA_PRADESH_CITIES + [c for c in OTHER_MAJOR_CITIES if c not in ANDHRA_PRADESH_CITIES]
