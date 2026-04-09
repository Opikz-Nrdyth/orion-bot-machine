# history.py - History Management System

import json
import os
from datetime import datetime
from pathlib import Path

HISTORY_FILE = "database/history.json"
HISTORY_DIR = "history_logs"

# Ensure history directory exists
os.makedirs(HISTORY_DIR, exist_ok=True)

def init_history():
    """Initialize empty history file if not exists"""
    if not os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2, ensure_ascii=False)

def save_to_history(metadata, input_data):
    """
    Save automation run to history
    
    Args:
        metadata: {tanggal, shift, shift_head, sheet, qc}
        input_data: list of items [{spk, no_mc, nama_produk, ...}, ...]
    """
    init_history()
    
    try:
        # Load existing history
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            history = json.load(f)
        
        # Create new history entry
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Calculate statistics
        stats = calculate_stats(input_data)
        
        entry = {
            "run_id": run_id,
            "timestamp": datetime.now().isoformat(),
            "metadata": metadata,
            "stats": stats,
            "items_count": len(input_data),
            "input_data": input_data
        }
        
        # Add to history
        history.append(entry)
        
        # Save history
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2, ensure_ascii=False)
        
        # Also save individual log file for archive
        log_filename = os.path.join(HISTORY_DIR, f"run_{run_id}.json")
        with open(log_filename, "w", encoding="utf-8") as f:
            json.dump(entry, f, indent=2, ensure_ascii=False)
        
        print(f"✅ History saved: {run_id}")
        return run_id
    
    except Exception as e:
        print(f"❌ Error saving history: {str(e)}")
        return None

def calculate_stats(input_data):
    """Calculate statistics from input data"""
    if not input_data:
        return {
            "total": 0,
            "selesai": 0,
            "gagal": 0,
            "outstanding": 0,
            "belum_terinput": 0,
            "success_rate": 0
        }
    
    stats = {
        "total": len(input_data),
        "selesai": 0,
        "gagal": 0,
        "outstanding": 0,
        "belum_terinput": 0
    }
    
    for item in input_data:
        status = item.get("status", "belum terinput").lower()
        if "selesai" in status:
            stats["selesai"] += 1
        elif "gagal" in status:
            stats["gagal"] += 1
        elif "outstanding" in status:
            stats["outstanding"] += 1
        else:
            stats["belum_terinput"] += 1
    
    # Calculate success rate
    if stats["total"] > 0:
        stats["success_rate"] = round((stats["selesai"] / stats["total"]) * 100, 2)
    else:
        stats["success_rate"] = 0
    
    return stats

def get_all_history():
    """Get all history entries"""
    init_history()
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return []

def filter_history(tanggal=None, shift=None, search_term=None):
    """
    Filter history by date and/or shift
    
    Args:
        tanggal: YYYY-MM-DD format
        shift: "S1", "S2", "S3" or "Shift 1", "Shift 2", "Shift 3"
        search_term: SPK, MC, or nama produk
    
    Returns:
        list of filtered history entries
    """
    history = get_all_history()
    filtered = history
    
    # Filter by tanggal
    if tanggal:
        filtered = [
            h for h in filtered 
            if h["metadata"].get("tanggal") == tanggal
        ]
    
    # Filter by shift
    if shift:
        # Normalize shift format
        shift_normalized = shift.replace("Shift ", "S").replace("shift ", "S").upper()
        filtered = [
            h for h in filtered 
            if (h["metadata"].get("shift", "").replace("Shift ", "S").replace("shift ", "S").upper() == shift_normalized 
                or h["metadata"].get("shift", "").upper() == shift_normalized)
        ]
    
    # Filter by search term (SPK, MC, Produk)
    if search_term:
        search_lower = search_term.lower()
        filtered_search = []
        for h in filtered:
            items = h.get("input_data", [])
            if any(
                search_lower in item.get("spk", "").lower()
                or search_lower in item.get("no_mc", "").lower()
                or search_lower in item.get("nama_produk", "").lower()
                for item in items
            ):
                filtered_search.append(h)
        filtered = filtered_search
    
    return filtered

def get_history_summary():
    """Get summary statistics of all history"""
    history = get_all_history()
    
    if not history:
        return {
            "total_runs": 0,
            "total_items": 0,
            "total_success": 0,
            "total_fail": 0,
            "average_success_rate": 0,
            "by_shift": {},
            "by_date": {}
        }
    
    total_items = sum(h.get("items_count", 0) for h in history)
    total_success = sum(h.get("stats", {}).get("selesai", 0) for h in history)
    total_fail = sum(h.get("stats", {}).get("gagal", 0) for h in history)
    
    # Group by shift
    by_shift = {}
    by_date = {}
    
    for h in history:
        shift = h.get("metadata", {}).get("shift", "Unknown")
        date = h.get("metadata", {}).get("tanggal", "Unknown")
        
        # By shift
        if shift not in by_shift:
            by_shift[shift] = {"count": 0, "success": 0, "fail": 0}
        by_shift[shift]["count"] += h.get("items_count", 0)
        by_shift[shift]["success"] += h.get("stats", {}).get("selesai", 0)
        by_shift[shift]["fail"] += h.get("stats", {}).get("gagal", 0)
        
        # By date
        if date not in by_date:
            by_date[date] = {"count": 0, "success": 0, "fail": 0}
        by_date[date]["count"] += h.get("items_count", 0)
        by_date[date]["success"] += h.get("stats", {}).get("selesai", 0)
        by_date[date]["fail"] += h.get("stats", {}).get("gagal", 0)
    
    avg_success_rate = 0
    if total_items > 0:
        avg_success_rate = round((total_success / total_items) * 100, 2)
    
    return {
        "total_runs": len(history),
        "total_items": total_items,
        "total_success": total_success,
        "total_fail": total_fail,
        "average_success_rate": avg_success_rate,
        "by_shift": by_shift,
        "by_date": by_date
    }

def get_history_detail(run_id):
    """Get detail of specific history run"""
    history = get_all_history()
    for h in history:
        if h.get("run_id") == run_id:
            return h
    
    # Try loading from individual log file
    log_path = os.path.join(HISTORY_DIR, f"run_{run_id}.json")
    if os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    
    return None

def export_history_csv(tanggal=None, shift=None):
    """
    Export history to CSV format
    
    Returns:
        CSV string
    """
    filtered = filter_history(tanggal=tanggal, shift=shift)
    
    if not filtered:
        return "No data"
    
    csv_lines = [
        "Run ID,Tanggal,Shift,Sheet,QC,Total Items,Success,Fail,Outstanding,Success Rate (%),Timestamp"
    ]
    
    for h in filtered:
        run_id = h.get("run_id", "")
        metadata = h.get("metadata", {})
        stats = h.get("stats", {})
        timestamp = h.get("timestamp", "")
        
        line = f'{run_id},{metadata.get("tanggal", "")},{metadata.get("shift", "")},{metadata.get("sheet", "")},{metadata.get("qc", "")},{stats.get("total", 0)},{stats.get("selesai", 0)},{stats.get("gagal", 0)},{stats.get("outstanding", 0)},{stats.get("success_rate", 0)},{timestamp}'
        csv_lines.append(line)
    
    return "\n".join(csv_lines)

def cleanup_old_history(days=30):
    """
    Delete history entries older than X days
    
    Args:
        days: number of days to keep
    """
    init_history()
    
    try:
        from datetime import timedelta
        
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            history = json.load(f)
        
        cutoff_date = datetime.now() - timedelta(days=days)
        
        cleaned = []
        removed_count = 0
        
        for h in history:
            try:
                timestamp = datetime.fromisoformat(h.get("timestamp", ""))
                if timestamp > cutoff_date:
                    cleaned.append(h)
                else:
                    removed_count += 1
                    # Delete individual log file too
                    run_id = h.get("run_id", "")
                    log_path = os.path.join(HISTORY_DIR, f"run_{run_id}.json")
                    if os.path.exists(log_path):
                        os.remove(log_path)
            except:
                cleaned.append(h)
        
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(cleaned, f, indent=2, ensure_ascii=False)
        
        print(f"✅ Cleaned {removed_count} old entries")
        return True
    
    except Exception as e:
        print(f"❌ Error cleaning history: {str(e)}")
        return False