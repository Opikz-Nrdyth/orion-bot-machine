# extractor.py
import pandas as pd
import json
import re
from openpyxl import load_workbook   # <-- WAJIB ADA DI ATAS
from model_data import enrich_items_with_warnings, update_model_from_items


def load_mapping():
    with open("database/excell_mapping.json", "r") as f:
        return json.load(f)


def extract_excel(file_path, sheet_name, shift, tanggal, shift_head, qc):
    if not isinstance(file_path, str):
        file_path.seek(0)
        temp_path = "temp_uploaded_excel.xlsx"
        with open(temp_path, "wb") as f:
            f.write(file_path.read())
        file_path = temp_path
        
    mapping = load_mapping()
    df = pd.read_excel(file_path, sheet_name=sheet_name, header=None, engine="openpyxl")

    # === LOAD EXCEL UNTUK KOMENTAR ===
    wb = load_workbook(file_path, data_only=True)
    ws = wb[sheet_name]
    # =================================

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

        if pd.isna(spk) or str(spk).strip() == "":
            continue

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

            if pd.isna(weight_raw) or weight_raw == 0:
                continue

            default_note = r["note"]

            if default_note.upper() == "LAIN-LAIN":
                cell_address = f"{r['weight']}{row}"
                comment_obj = ws[cell_address].comment

                if comment_obj:
                    raw_comment = comment_obj.text.strip()
                    clean_comment = re.sub(r"^[^:]+:\s*", "", raw_comment).strip()
                    final_note = clean_comment if clean_comment else "Kotor Oli"
                else:
                    final_note = "Kotor Oli"
            else:
                final_note = default_note

            if reason not in merged:
                merged[reason] = {}
           
            if final_note not in merged[reason]:
                merged[reason][final_note] = 0.0

            merged[reason][final_note] += float(weight_raw)

        reject_list = []

        for reason, notes in merged.items():
            total_weight = sum(notes.values())

            if len(notes) == 1:
                # hanya 1 note → tampilkan biasa
                note_parts = list(notes.keys())
            else:
                # lebih dari 1 → tampilkan dengan berat
                note_parts = [
                    f"{note} ({round(w, 2)})"
                    for note, w in notes.items()
                ]

            reject_list.append({
                "reason": reason,
                "weight": round(total_weight, 2),
                "note": " + ".join(note_parts)
            })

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
            "note": "",
            "warnings": {}  # Akan diisi oleh anomaly detection
        }

        results.append(record)

    # =====================================================
    # ANOMALY DETECTION - Cek penyimpangan dari model
    # Ini TIDAK mengubah nilai, hanya menambahkan warnings
    # =====================================================
    results = enrich_items_with_warnings(results)

    # =====================================================
    # UPDATE MODEL - Tambahkan data baru ke model statistik
    # Agar model semakin pintar dari waktu ke waktu
    # =====================================================
    update_model_from_items(results)

    # FINAL JSON
    shift_code = "Shift 1" if shift == "S1" else "Shift 2" if shift == "S2" else "Shift 3"

    return [
        {
            "tanggal": tanggal,
            "shift": shift_code,
            "shift_head": shift_head,
            "sheet": sheet_name,
            "qc": qc
        },
        {
            "input": results
        }
    ]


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
    return int(ct_value + 0.3)


def skip_validation(params):
    if pd.isna(params) or str(params).strip() == "" or str(params).strip() in ["0.0", "0"]:
        return True
    return False