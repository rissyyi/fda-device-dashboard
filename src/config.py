"""Settings shared by the fetch script and the app."""

BASE_URL = "https://api.fda.gov/device/event.json"

# FDA product codes, checked against the openFDA classification endpoint.
DEVICE_GROUPS = {
    "Compression therapy": {
        "JOW": "Sleeve, Limb, Compressible (21 CFR 870.5800)",
        "IRP": "Massager, Powered Inflatable Tube (21 CFR 890.5650)",
    },
    "Diabetes devices": {
        "LZG": "Pump, Infusion, Insulin (21 CFR 880.5725)",
        "QFG": "Alternate Controller Enabled Insulin Infusion Pump (21 CFR 880.5730)",
        "MDS": "Sensor, Glucose, Invasive",
    },
    "Cardiac rhythm": {
        "DXY": "Implantable Pacemaker Pulse-Generator (21 CFR 870.3610)",
    },
}

ALL_CODES = [code for group in DEVICE_GROUPS.values() for code in group]

START_DATE = "20210101"   # five full years plus 2026
END_DATE = "20261231"