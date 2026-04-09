# extractor.py
import pandas as pd
import json
import re

def load_mapping():
    with open("database/excell_mapping.json", "r") as f:
        return json.load(f)


def extract_excel(file_path, sheet_name, shift, tanggal, shift_head, qc):
    mapping = load_mapping()
    df = pd.read_excel(file_path, sheet_name=sheet_name, header=None)

    row_start = mapping["row_start"]
    results = []
    spk_regex = re.compile(mapping["spk_rule"])

    columns = mapping["columns"]
    shifts = mapping["shift_columns"]
    downtime_map = mapping["downtime"]
    reject_map = mapping["reject"]

    # LOOP per row
    for row in range(row_start, len(df) + 1):
        no_mc = df.at[row - 1, col_to_idx(columns["no_mc"])]
        nama_produk = df.at[row - 1, col_to_idx(columns["nama_produk"])]
        warna = df.at[row - 1, col_to_idx(columns["warna"])]
        spk = df.at[row - 1, col_to_idx(columns["spk"])]

        # Skip jika SPK kosong
        if pd.isna(spk) or str(spk).strip() == "":
            continue

        # Validasi SPK format
        if not spk_regex.match(str(spk).strip()):
            continue

        

        # SHIFT COLUMN
        weight_col = shifts[shift]["weight"]
        ct_col = shifts[shift]["ct"]
        cavity_col = shifts[shift]["cavity"]
        qty_col = shifts[shift]["qty"]
        pcs_val = df.at[row - 1, col_to_idx(qty_col)]

        weight = df.at[row - 1, col_to_idx(weight_col)]
        ct = df.at[row - 1, col_to_idx(ct_col)]
        cavity = df.at[row - 1, col_to_idx(cavity_col)]

        if skip_validation(weight):
            continue
        if skip_validation(ct):
            continue
        if skip_validation(pcs_val):
            continue
        
        

        # ---------------------- DOWNTIME ----------------------
        downtime_list = []
        for reason, dtmap in downtime_map.items():
            minute = df.at[row - 1, col_to_idx(dtmap[shift]["minute"])]
            note = df.at[row - 1, col_to_idx(dtmap[shift]["note"])]

            if pd.isna(minute) or minute == "" or minute == 0.0 or minute == "0.0":
                continue
            downtime_list.append({
                "reason": reason.title(),
                "maintenanceDT": "OTHER",
                "time": int(minute),
                "note": "" if pd.isna(note) else str(note)
            })

        # ---------------------- REJECT ----------------------
        merged = {}
        for r in reject_map[shift]:
            reason = r["reason"]
            weight_raw = df.at[row - 1, col_to_idx(r["weight"])]
            note_text = r["note"]

            if pd.isna(weight_raw) or weight_raw == 0:
                continue

            if reason not in merged:
                merged[reason] = { "reason": reason, "weight": 0.0, "note": "" }

            print(f"weight_raw: {weight_raw} ({type(weight_raw)})")
            print(f"merged[{reason}]: {merged[reason]['weight']} ({type(merged[reason]['weight'])})")
            merged[reason]["weight"] = weight_raw

            if note_text:
                if merged[reason]["note"] == "":
                    merged[reason]["note"] = note_text
                else:
                    merged[reason]["note"] += f" + {note_text}"

        reject_list = list(merged.values())

        # ---------------------- FINAL RECORD ----------------------
        record = {
            "no_mc": "" if pd.isna(no_mc) else str(no_mc),
            "nama_produk": "" if pd.isna(nama_produk) else str(nama_produk),
            "warna": "" if pd.isna(warna) else str(warna),
            "spk": str(spk),
            "weight": "" if pd.isna(weight) else str(weight),
            "ct": "" if pd.isna(ct) else str(round_ct(ct)),
            "pcs": "" if pd.isna(pcs_val) else str(int(pcs_val)),
            "cavity": "" if pd.isna(cavity) else str(cavity),
            "downtime": downtime_list,
            "reject": reject_list,
            "status": "belum terinput",
            "note": ""
        }

        results.append(record)

    # ---------------- FINAL JSON STRUCT ---------------------
    shift_code = "Shift 1"
    if shift == "S1":
        shift_code = "Shift 1"
    if shift == "S2":
        shift_code = "Shift 2"
    if shift == "S3":
        shift_code = "Shift 3"
    output_json = [ 
        {
            "tanggal": tanggal,
            "shift": shift_code,
            "shift_head": shift_head,
            "sheet":sheet_name,
            "qc": qc
        },
        {
            "input": results
        }
    ]

    return output_json


def col_to_idx(col):
    col = col.strip().upper()
    total = 0
    for char in col:
        total = total * 26 + (ord(char) - ord("A") + 1)
    return total - 1

def round_ct(ct_value):
    try:
        ct_value = float(ct_value)
    except:
        return ""

    desimal = ct_value - int(ct_value)

    if desimal >= 0.7:
        return int(ct_value) + 1
    else:
        return int(ct_value)
    
def skip_validation(params):
    if pd.isna(params) or str(params).strip() == "" or str(params).strip() == "0.0" or str(params).strip() == 0.0:
        return True
    return False
    