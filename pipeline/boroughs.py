"""Canonical list of the 33 London local authorities.

One row per borough: ONS code (used by UK HPI), the display name (used by the
map), and the district name as it appears in Price Paid Data.
"""

BOROUGHS = [
    ("E09000001", "City of London", "CITY OF LONDON"),
    ("E09000002", "Barking and Dagenham", "BARKING AND DAGENHAM"),
    ("E09000003", "Barnet", "BARNET"),
    ("E09000004", "Bexley", "BEXLEY"),
    ("E09000005", "Brent", "BRENT"),
    ("E09000006", "Bromley", "BROMLEY"),
    ("E09000007", "Camden", "CAMDEN"),
    ("E09000008", "Croydon", "CROYDON"),
    ("E09000009", "Ealing", "EALING"),
    ("E09000010", "Enfield", "ENFIELD"),
    ("E09000011", "Greenwich", "GREENWICH"),
    ("E09000012", "Hackney", "HACKNEY"),
    ("E09000013", "Hammersmith and Fulham", "HAMMERSMITH AND FULHAM"),
    ("E09000014", "Haringey", "HARINGEY"),
    ("E09000015", "Harrow", "HARROW"),
    ("E09000016", "Havering", "HAVERING"),
    ("E09000017", "Hillingdon", "HILLINGDON"),
    ("E09000018", "Hounslow", "HOUNSLOW"),
    ("E09000019", "Islington", "ISLINGTON"),
    ("E09000020", "Kensington and Chelsea", "KENSINGTON AND CHELSEA"),
    ("E09000021", "Kingston upon Thames", "KINGSTON UPON THAMES"),
    ("E09000022", "Lambeth", "LAMBETH"),
    ("E09000023", "Lewisham", "LEWISHAM"),
    ("E09000024", "Merton", "MERTON"),
    ("E09000025", "Newham", "NEWHAM"),
    ("E09000026", "Redbridge", "REDBRIDGE"),
    ("E09000027", "Richmond upon Thames", "RICHMOND UPON THAMES"),
    ("E09000028", "Southwark", "SOUTHWARK"),
    ("E09000029", "Sutton", "SUTTON"),
    ("E09000030", "Tower Hamlets", "TOWER HAMLETS"),
    ("E09000031", "Waltham Forest", "WALTHAM FOREST"),
    ("E09000032", "Wandsworth", "WANDSWORTH"),
    ("E09000033", "Westminster", "CITY OF WESTMINSTER"),
]

LONDON_REGION_CODE = "E12000007"

CODE_TO_NAME = {c: n for c, n, _ in BOROUGHS}
PPD_TO_NAME = {p: n for _, n, p in BOROUGHS}
NAME_TO_CODE = {n: c for c, n, _ in BOROUGHS}
