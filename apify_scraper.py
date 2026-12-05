import os
import sys
import argparse
import requests
import json

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True, help="URL Postingan Instagram")
    parser.add_argument("--limit", type=int, default=50, help="Batas komentar")
    parser.add_argument("--output", required=True, help="Output file JSON")
    args = parser.parse_args()

    token = os.getenv("APIFY_API_TOKEN")
    if not token:
        print("APIFY_API_TOKEN tidak ditemukan di .env", file=sys.stderr)
        return 1

    # MENGGUNAKAN ACTOR RESMI APIFY
    actor_id = "apify~instagram-scraper"
    api_url = f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items?token={token}"

    payload = {
        "directUrls": [args.url],
        "resultsType": "comments", 
        "resultsLimit": args.limit
    }

    print(f"Mengirim permintaan ke Apify ({actor_id}) untuk URL: {args.url}...")
    print(f"Target limit: {args.limit} komentar")
    
    try:
        response = requests.post(
            api_url, 
            json=payload, 
            timeout=300,
            headers={"Content-Type": "application/json"}
        )
        
        if response.status_code not in [200, 201]:
            print(f"Apify Error (HTTP {response.status_code}): {response.text}", file=sys.stderr)
            return 1
            
        data = response.json()
        
        if not isinstance(data, list):
            print(f"Respon Apify tidak valid: {type(data)}", file=sys.stderr)
            return 1
            
        # Simpan hasil ke file JSON dengan encoding UTF-8
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            
        print(f"Berhasil mendapatkan {len(data)} item dari Apify.")
        
        if len(data) < args.limit:
            print(f"Peringatan: Hanya mendapat {len(data)} dari {args.limit} komentar yang diminta.")
            print("Instagram membatasi akses anonim. Ini adalah batasan platform, bukan bug.")
        
        return 0

    except requests.Timeout:
        print("Request ke Apify timeout. Coba kurangi limit atau coba lagi nanti.", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Terjadi kesalahan: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())