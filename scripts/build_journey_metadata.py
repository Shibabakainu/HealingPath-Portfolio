"""Offline, reviewable projection. Production never imports research candidates."""

import json
from pathlib import Path

from scripts.analyze_journey_metadata import (
    CANDIDATE_PATH, REVIEW_PATH, SPOTS_PATH, read_json, validate_records,
)


OUTPUT = Path(__file__).resolve().parent.parent / "data/journey_metadata.json"
# Short visitor-facing translations of the finalized access boundaries, not activities.
ACCESS_NOTES = {
    "kobe-forest-botanical-garden": "正門・料金所への入口は公式アクセス情報で確認してください。駐車場・バス停の配置変更があるため、園の中心点を入口として案内しません。",
    "aina-satoyama-park": "徒歩では藍那歩行者口を確認してください。藍那駅、車の料金ゲート、他の連絡口は別の場所です。入口後も園内移動が必要です。",
    "suma-rikyu-park": "正門到着後も入園手続きと、噴水広場・植物展示・潮見台休憩所までの園内移動が必要です。",
    "sorakuen-garden": "南側の正門・入園手続きは公式案内をご確認ください。庭園内には石橋や段差があり、入口と池の鑑賞場所は別です。",
    "nunobiki-herb-garden": "目的地は山頂駅側の展望プラザです。山麓駅の乗車・入園手続き、ロープウェイ等の移動と、他の庭園への移動は別です。徒歩の概算に乗車・待ち時間は含みません。ハイキングでの入園条件も公式案内で確認してください。",
    "nunobiki-falls": "目的地は雄滝前の歩道橋上の展望地点です。新神戸駅側からは坂道・階段を含む徒歩移動があり、他の滝や休憩所への移動は別です。橋の通行を妨げない場所を現地で確認してください。",
    "kikuseidai": "目的地は掬星台の展望広場内です。山上への交通と、星の駅から広場への移動は別途確認してください。徒歩計算にはケーブル・ロープウェイの乗車や待ち時間を含みません。",
    "rokko-alpine-botanical-garden": "東入口・西入口とバス停は別の場所です。山上交通、入園手続きと園内移動を公式アクセス情報で確認してください。",
    "rokko-garden-terrace": "バス停と展望テラス・デッキ・塔は別の場所です。山上交通、園内の歩行や階段を公式案内で確認してください。",
    "sumaura-park": "駅の出入口は山麓公園への基点です。松林までの移動は別途確認してください。山上遊園・ロープウェイ・山頂はこの目的地に含みません。",
    "azur-maiko": "西側の園路への入口は、西駐車場・管理事務所側の公式アクセス情報をご確認ください。砂浜、東側の入口、隣の舞子公園は別です。",
    "maiko-park": "駅側の歩道橋・階段から芝生広場や海沿いへ進む道は、公式の写真付き案内をご確認ください。アジュール舞子や有料の海上施設とは別です。",
    "kobe-fruit-flower-park-ozo": "中央広場へ向かう入園ゲートを公式園内マップで確認してください。ホテル、駐車場、果樹園、各施設の入口は別です。",
    "kobe-sports-park": "駅と公園内の広場・自然エリアは別です。駅からの出口、園路と選んだ自然エリアへの移動を公式アクセス・園内マップで確認してください。",
    "hiyodorigoe-forest-park": "北園のひよどり台メイン出入口は公式マップで確認してください。南園の眺望エリアへは橋を経由する別の移動が必要です。近隣の公園・墓園とは別です。",
    "okusuma-park": "奥須磨公園前バス停側の公園入口と、池・芝生広場までの道は公式アクセス情報で確認してください。池ごとに園内移動が必要です。",
    "kabutoyama-forest-park": "正面入口とパークセンター、他の入口は別です。池・レストハウス・展望台への園内移動を公式マップで確認してください。山頂への登山は含みません。",
    "shukugawa-riverside-greenway": "目的地はこほろぎばし西詰の河川沿いの地点です。河岸への下り口や立ち止まる場所を保証しません。季節の通行案内と河川の状況を確認してください。",
}


def project_records(records):
    result = []
    for record in records:
        internal = record["runtime_route_status"] == "INTERNAL_ROUTE_READY"
        if record["runtime_policy_review_status"] != "RESEARCHER_APPROVED":
            raise ValueError("Runtime policy has not been approved")
        if internal and record["review_status"] != "RESEARCHER_APPROVED":
            raise ValueError("Internal target has not been approved")
        item = {
            "spot_id": record["spot_id"], "spot_name": record["spot_name"],
            "runtime_route_status": record["runtime_route_status"],
            "official_access_url": record["official_visitor_url"],
            "access_note": ACCESS_NOTES[record["spot_id"]],
        }
        if internal:
            item["arrival"] = {key: record["arrival_point"][key] for key in
                               ("label", "latitude", "longitude", "type", "access_stage_type")}
        # A fallback deliberately has no arrival object or numeric staging values.
        result.append(item)
    return result


def main():
    records = read_json(CANDIDATE_PATH)
    validate_records(records, read_json(SPOTS_PATH), REVIEW_PATH.read_text(encoding="utf-8"))
    OUTPUT.write_text(json.dumps(project_records(records), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
