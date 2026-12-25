/* Display-only translations keyed by canonical spot_id. No research attributes. */
(function(root){
 const spots={
  "kobe-forest-botanical-garden": {
    "ja": {
      "name": "神戸市立森林植物園",
      "description": "六甲の山並みを背景に樹木を観察できる広い植物園です。",
      "area": "神戸市北区"
    },
    "en": {
      "name": "Kobe Forest Botanical Garden",
      "description": "A spacious botanical garden for observing trees against the Rokko mountains.",
      "area": "Kita Ward, Kobe"
    }
  },
  "aina-satoyama-park": {
    "ja": {
      "name": "あいな里山公園",
      "description": "神戸市北区にある里山景観を生かした公園です。",
      "area": "神戸市北区"
    },
    "en": {
      "name": "Aina Satoyama Park",
      "description": "A park in Kita Ward, Kobe, featuring a satoyama rural landscape.",
      "area": "Kita Ward, Kobe"
    }
  },
  "suma-rikyu-park": {
    "ja": {
      "name": "神戸市立須磨離宮公園",
      "description": "噴水広場、日本庭園、植物園を含む須磨の公園です。",
      "area": "神戸市須磨区"
    },
    "en": {
      "name": "Kobe Suma Rikyu Park",
      "description": "A park in Suma with a fountain plaza, Japanese garden and botanical garden.",
      "area": "Suma Ward, Kobe"
    }
  },
  "sorakuen-garden": {
    "ja": {
      "name": "神戸市立相楽園",
      "description": "神戸市中心部にある池泉回遊式の日本庭園です。",
      "area": "神戸市中央区"
    },
    "en": {
      "name": "Sorakuen Garden",
      "description": "A Japanese stroll garden around a pond in central Kobe.",
      "area": "Chuo Ward, Kobe"
    }
  },
  "nunobiki-herb-garden": {
    "ja": {
      "name": "神戸布引ハーブ園／ロープウェイ",
      "description": "新神戸からロープウェイで訪れる、庭園と眺望を楽しめる施設です。",
      "area": "神戸市中央区"
    },
    "en": {
      "name": "Kobe Nunobiki Herb Gardens / Ropeway",
      "description": "A garden and scenic-view facility reached by ropeway from Shin-Kobe.",
      "area": "Chuo Ward, Kobe"
    }
  },
  "nunobiki-falls": {
    "ja": {
      "name": "布引の滝",
      "description": "新神戸駅の山側から歩いて訪れる布引の滝周辺です。",
      "area": "神戸市中央区"
    },
    "en": {
      "name": "Nunobiki Falls",
      "description": "The Nunobiki Falls area, reached on foot on the mountain side of Shin-Kobe Station.",
      "area": "Chuo Ward, Kobe"
    }
  },
  "kikuseidai": {
    "ja": {
      "name": "掬星台",
      "description": "摩耶山にある、神戸市街と大阪湾を見渡す展望台です。",
      "area": "神戸市灘区"
    },
    "en": {
      "name": "Kikuseidai",
      "description": "A viewpoint on Mount Maya overlooking Kobe and Osaka Bay.",
      "area": "Nada Ward, Kobe"
    }
  },
  "rokko-alpine-botanical-garden": {
    "ja": {
      "name": "六甲高山植物園",
      "description": "六甲山頂付近で高山植物や湿地を観察できる植物園です。",
      "area": "神戸市灘区"
    },
    "en": {
      "name": "Rokko Alpine Botanical Garden",
      "description": "A botanical garden near the top of Mount Rokko with alpine plants and wetland areas.",
      "area": "Nada Ward, Kobe"
    }
  },
  "rokko-garden-terrace": {
    "ja": {
      "name": "六甲ガーデンテラス",
      "description": "六甲山上にある、眺望と屋外散策を楽しめるエリアです。",
      "area": "神戸市灘区"
    },
    "en": {
      "name": "Rokko Garden Terrace",
      "description": "An area on Mount Rokko for scenic views and outdoor walks.",
      "area": "Nada Ward, Kobe"
    }
  },
  "sumaura-park": {
    "ja": {
      "name": "須磨浦公園",
      "description": "須磨の海辺と山麓に広がる公園です。",
      "area": "神戸市須磨区"
    },
    "en": {
      "name": "Sumaura Park",
      "description": "A park extending along the Suma coast and mountain foothills.",
      "area": "Suma Ward, Kobe"
    }
  },
  "azur-maiko": {
    "ja": {
      "name": "アジュール舞子",
      "description": "明石海峡大橋に近い海辺の公園です。",
      "area": "神戸市垂水区"
    },
    "en": {
      "name": "Azur Maiko",
      "description": "A seaside park near the Akashi Kaikyo Bridge.",
      "area": "Tarumi Ward, Kobe"
    }
  },
  "maiko-park": {
    "ja": {
      "name": "兵庫県立舞子公園",
      "description": "明石海峡大橋のたもとにある芝生広場とプロムナードを備えた公園です。",
      "area": "神戸市垂水区"
    },
    "en": {
      "name": "Hyogo Prefectural Maiko Park",
      "description": "A park at the foot of the Akashi Kaikyo Bridge with lawns and a promenade.",
      "area": "Tarumi Ward, Kobe"
    }
  },
  "kobe-fruit-flower-park-ozo": {
    "ja": {
      "name": "神戸フルーツ・フラワーパーク大沢",
      "description": "神戸市北区大沢にある、果樹園や花に親しめる道の駅・観光施設です。",
      "area": "神戸市北区"
    },
    "en": {
      "name": "Kobe Fruit & Flower Park Ozo",
      "description": "A roadside station and visitor facility in Ozo, Kita Ward, Kobe, with orchards and flowers.",
      "area": "Kita Ward, Kobe"
    }
  },
  "kobe-sports-park": {
    "ja": {
      "name": "神戸総合運動公園",
      "description": "須磨区にある、広い緑地と運動施設を含む公園です。",
      "area": "神戸市須磨区"
    },
    "en": {
      "name": "Kobe Sports Park",
      "description": "A park in Suma Ward with extensive green spaces and sports facilities.",
      "area": "Suma Ward, Kobe"
    }
  },
  "hiyodorigoe-forest-park": {
    "ja": {
      "name": "ひよどりごえ森林公園",
      "description": "自然林と遊歩道、展望を備える大きな森林公園です。",
      "area": "神戸市北区・長田区"
    },
    "en": {
      "name": "Hiyodorigoe Forest Park",
      "description": "A large forest park with natural woodland, walking paths and viewpoints.",
      "area": "Kita / Nagata Wards, Kobe"
    }
  },
  "okusuma-park": {
    "ja": {
      "name": "奥須磨公園",
      "description": "池、小川、芝生広場を備える須磨の総合公園です。",
      "area": "神戸市須磨区"
    },
    "en": {
      "name": "Okusuma Park",
      "description": "A park in Suma with ponds, streams and lawns.",
      "area": "Suma Ward, Kobe"
    }
  },
  "kabutoyama-forest-park": {
    "ja": {
      "name": "兵庫県立甲山森林公園",
      "description": "甲山の山麓に広がる森林公園です。",
      "area": "西宮市"
    },
    "en": {
      "name": "Hyogo Prefectural Kabutoyama Forest Park",
      "description": "A forest park at the foot of Mount Kabutoyama.",
      "area": "Nishinomiya"
    }
  },
  "shukugawa-riverside-greenway": {
    "ja": {
      "name": "夙川河川敷緑地",
      "description": "夙川沿いに約4km続く河川敷の都市公園です。",
      "area": "西宮市"
    },
    "en": {
      "name": "Shukugawa Riverside Greenway",
      "description": "An urban riverside park extending about 4 km along the Shukugawa River.",
      "area": "Nishinomiya"
    }
  }
};
 const messages={
  "spot.kobe-forest-botanical-garden.name": [
    "神戸市立森林植物園",
    "Kobe Forest Botanical Garden"
  ],
  "spot.kobe-forest-botanical-garden.description": [
    "六甲の山並みを背景に樹木を観察できる広い植物園です。",
    "A spacious botanical garden for observing trees against the Rokko mountains."
  ],
  "spot.kobe-forest-botanical-garden.area": [
    "神戸市北区",
    "Kita Ward, Kobe"
  ],
  "spot.kobe-forest-botanical-garden.access": [
    "正門・料金所への入口は公式アクセス情報で確認してください。駐車場・バス停の配置変更があるため、園の中心点を入口として案内しません。",
    "Check official access information for the main entrance and ticket gate. Parking and bus-stop layouts may change, so the center of the garden is not used as an entrance."
  ],
  "spot.aina-satoyama-park.name": [
    "あいな里山公園",
    "Aina Satoyama Park"
  ],
  "spot.aina-satoyama-park.description": [
    "神戸市北区にある里山景観を生かした公園です。",
    "A park in Kita Ward, Kobe, featuring a satoyama rural landscape."
  ],
  "spot.aina-satoyama-park.area": [
    "神戸市北区",
    "Kita Ward, Kobe"
  ],
  "spot.aina-satoyama-park.access": [
    "徒歩では藍那歩行者口を確認してください。藍那駅、車の料金ゲート、他の連絡口は別の場所です。入口後も園内移動が必要です。",
    "For walking access, check the Aina pedestrian entrance. Aina Station, the vehicle toll gate and other entrances are separate locations. Travel within the park is also required."
  ],
  "spot.suma-rikyu-park.name": [
    "神戸市立須磨離宮公園",
    "Kobe Suma Rikyu Park"
  ],
  "spot.suma-rikyu-park.description": [
    "噴水広場、日本庭園、植物園を含む須磨の公園です。",
    "A park in Suma with a fountain plaza, Japanese garden and botanical garden."
  ],
  "spot.suma-rikyu-park.area": [
    "神戸市須磨区",
    "Suma Ward, Kobe"
  ],
  "spot.suma-rikyu-park.access": [
    "正門到着後も入園手続きと、噴水広場・植物展示・潮見台休憩所までの園内移動が必要です。",
    "After reaching the main gate, admission procedures and travel within the park to the fountain plaza, plant displays or Shiomidai rest area are still required."
  ],
  "spot.suma-rikyu-park.arrival": [
    "正門（本園）南側歩行者ゲート",
    "Southern pedestrian gate of the main entrance (main garden)"
  ],
  "spot.sorakuen-garden.name": [
    "神戸市立相楽園",
    "Sorakuen Garden"
  ],
  "spot.sorakuen-garden.description": [
    "神戸市中心部にある池泉回遊式の日本庭園です。",
    "A Japanese stroll garden around a pond in central Kobe."
  ],
  "spot.sorakuen-garden.area": [
    "神戸市中央区",
    "Chuo Ward, Kobe"
  ],
  "spot.sorakuen-garden.access": [
    "南側の正門・入園手続きは公式案内をご確認ください。庭園内には石橋や段差があり、入口と池の鑑賞場所は別です。",
    "Check official guidance for the southern main gate and admission. The garden has stone bridges and steps; the entrance and pond-viewing area are separate."
  ],
  "spot.nunobiki-herb-garden.name": [
    "神戸布引ハーブ園／ロープウェイ",
    "Kobe Nunobiki Herb Gardens / Ropeway"
  ],
  "spot.nunobiki-herb-garden.description": [
    "新神戸からロープウェイで訪れる、庭園と眺望を楽しめる施設です。",
    "A garden and scenic-view facility reached by ropeway from Shin-Kobe."
  ],
  "spot.nunobiki-herb-garden.area": [
    "神戸市中央区",
    "Chuo Ward, Kobe"
  ],
  "spot.nunobiki-herb-garden.access": [
    "目的地は山頂駅側の展望プラザです。山麓駅の乗車・入園手続き、ロープウェイ等の移動と、他の庭園への移動は別です。徒歩の概算に乗車・待ち時間は含みません。ハイキングでの入園条件も公式案内で確認してください。",
    "The destination is the observation plaza near the upper ropeway station. Boarding and admission at the lower station, ropeway travel and access to other gardens are separate. The walking estimate excludes rides and waiting. Check official guidance for hiking admission conditions."
  ],
  "spot.nunobiki-herb-garden.arrival": [
    "山頂駅側・展望プラザ（園内の展望地点）",
    "Observation plaza near the upper station (garden viewpoint)"
  ],
  "spot.nunobiki-falls.name": [
    "布引の滝",
    "Nunobiki Falls"
  ],
  "spot.nunobiki-falls.description": [
    "新神戸駅の山側から歩いて訪れる布引の滝周辺です。",
    "The Nunobiki Falls area, reached on foot on the mountain side of Shin-Kobe Station."
  ],
  "spot.nunobiki-falls.area": [
    "神戸市中央区",
    "Chuo Ward, Kobe"
  ],
  "spot.nunobiki-falls.access": [
    "目的地は雄滝前の歩道橋上の展望地点です。新神戸駅側からは坂道・階段を含む徒歩移動があり、他の滝や休憩所への移動は別です。橋の通行を妨げない場所を現地で確認してください。",
    "The destination is a viewpoint on the footbridge in front of Ontaki Falls. Walking from Shin-Kobe involves slopes and stairs; other falls and rest areas require separate travel. Check where you can stop without obstructing bridge traffic."
  ],
  "spot.nunobiki-falls.arrival": [
    "雄滝前・狭ご路も橋の展望地点（歩道橋上）",
    "Viewpoint on the footbridge in front of Ontaki Falls"
  ],
  "spot.kikuseidai.name": [
    "掬星台",
    "Kikuseidai"
  ],
  "spot.kikuseidai.description": [
    "摩耶山にある、神戸市街と大阪湾を見渡す展望台です。",
    "A viewpoint on Mount Maya overlooking Kobe and Osaka Bay."
  ],
  "spot.kikuseidai.area": [
    "神戸市灘区",
    "Nada Ward, Kobe"
  ],
  "spot.kikuseidai.access": [
    "目的地は掬星台の展望広場内です。山上への交通と、星の駅から広場への移動は別途確認してください。徒歩計算にはケーブル・ロープウェイの乗車や待ち時間を含みません。",
    "The destination is within the Kikuseidai observation plaza. Check mountain transport and access from Hoshi Station separately. The walking calculation excludes cable-car and ropeway rides and waiting."
  ],
  "spot.kikuseidai.arrival": [
    "掬星台の展望広場（地図上の展望地点）",
    "Viewpoint within Kikuseidai observation plaza"
  ],
  "spot.rokko-alpine-botanical-garden.name": [
    "六甲高山植物園",
    "Rokko Alpine Botanical Garden"
  ],
  "spot.rokko-alpine-botanical-garden.description": [
    "六甲山頂付近で高山植物や湿地を観察できる植物園です。",
    "A botanical garden near the top of Mount Rokko with alpine plants and wetland areas."
  ],
  "spot.rokko-alpine-botanical-garden.area": [
    "神戸市灘区",
    "Nada Ward, Kobe"
  ],
  "spot.rokko-alpine-botanical-garden.access": [
    "東入口・西入口とバス停は別の場所です。山上交通、入園手続きと園内移動を公式アクセス情報で確認してください。",
    "The east and west entrances and bus stops are separate locations. Check official information for mountain transport, admission and travel within the garden."
  ],
  "spot.rokko-garden-terrace.name": [
    "六甲ガーデンテラス",
    "Rokko Garden Terrace"
  ],
  "spot.rokko-garden-terrace.description": [
    "六甲山上にある、眺望と屋外散策を楽しめるエリアです。",
    "An area on Mount Rokko for scenic views and outdoor walks."
  ],
  "spot.rokko-garden-terrace.area": [
    "神戸市灘区",
    "Nada Ward, Kobe"
  ],
  "spot.rokko-garden-terrace.access": [
    "バス停と展望テラス・デッキ・塔は別の場所です。山上交通、園内の歩行や階段を公式案内で確認してください。",
    "Bus stops are separate from the viewing terrace, deck and tower. Check official information for mountain transport, walking and steps within the area."
  ],
  "spot.sumaura-park.name": [
    "須磨浦公園",
    "Sumaura Park"
  ],
  "spot.sumaura-park.description": [
    "須磨の海辺と山麓に広がる公園です。",
    "A park extending along the Suma coast and mountain foothills."
  ],
  "spot.sumaura-park.area": [
    "神戸市須磨区",
    "Suma Ward, Kobe"
  ],
  "spot.sumaura-park.access": [
    "駅の出入口は山麓公園への基点です。松林までの移動は別途確認してください。山上遊園・ロープウェイ・山頂はこの目的地に含みません。",
    "The station entrance is a reference point for access to the foothill park. Check access to the pine grove separately. The mountaintop amusement park, ropeway and summit are not part of this destination."
  ],
  "spot.sumaura-park.arrival": [
    "山陽須磨浦公園駅の来訪者出入口（山麓公園へのアクセス参照点）",
    "Visitor entrance at Sanyo Sumaura-koen Station (reference point for the foothill park)"
  ],
  "spot.azur-maiko.name": [
    "アジュール舞子",
    "Azur Maiko"
  ],
  "spot.azur-maiko.description": [
    "明石海峡大橋に近い海辺の公園です。",
    "A seaside park near the Akashi Kaikyo Bridge."
  ],
  "spot.azur-maiko.area": [
    "神戸市垂水区",
    "Tarumi Ward, Kobe"
  ],
  "spot.azur-maiko.access": [
    "西側の園路への入口は、西駐車場・管理事務所側の公式アクセス情報をご確認ください。砂浜、東側の入口、隣の舞子公園は別です。",
    "For the entrance to the western park path, check official access information for the west parking and management-office side. The beach, eastern entrance and adjacent Maiko Park are separate."
  ],
  "spot.maiko-park.name": [
    "兵庫県立舞子公園",
    "Hyogo Prefectural Maiko Park"
  ],
  "spot.maiko-park.description": [
    "明石海峡大橋のたもとにある芝生広場とプロムナードを備えた公園です。",
    "A park at the foot of the Akashi Kaikyo Bridge with lawns and a promenade."
  ],
  "spot.maiko-park.area": [
    "神戸市垂水区",
    "Tarumi Ward, Kobe"
  ],
  "spot.maiko-park.access": [
    "駅側の歩道橋・階段から芝生広場や海沿いへ進む道は、公式の写真付き案内をご確認ください。アジュール舞子や有料の海上施設とは別です。",
    "Check the official illustrated guidance for paths from the station-side footbridge and steps to the lawns and seafront. This is separate from Azur Maiko and paid offshore facilities."
  ],
  "spot.kobe-fruit-flower-park-ozo.name": [
    "神戸フルーツ・フラワーパーク大沢",
    "Kobe Fruit & Flower Park Ozo"
  ],
  "spot.kobe-fruit-flower-park-ozo.description": [
    "神戸市北区大沢にある、果樹園や花に親しめる道の駅・観光施設です。",
    "A roadside station and visitor facility in Ozo, Kita Ward, Kobe, with orchards and flowers."
  ],
  "spot.kobe-fruit-flower-park-ozo.area": [
    "神戸市北区",
    "Kita Ward, Kobe"
  ],
  "spot.kobe-fruit-flower-park-ozo.access": [
    "中央広場へ向かう入園ゲートを公式園内マップで確認してください。ホテル、駐車場、果樹園、各施設の入口は別です。",
    "Check the official park map for the entrance gate toward the central plaza. The hotel, parking, orchards and individual facility entrances are separate."
  ],
  "spot.kobe-sports-park.name": [
    "神戸総合運動公園",
    "Kobe Sports Park"
  ],
  "spot.kobe-sports-park.description": [
    "須磨区にある、広い緑地と運動施設を含む公園です。",
    "A park in Suma Ward with extensive green spaces and sports facilities."
  ],
  "spot.kobe-sports-park.area": [
    "神戸市須磨区",
    "Suma Ward, Kobe"
  ],
  "spot.kobe-sports-park.access": [
    "駅と公園内の広場・自然エリアは別です。駅からの出口、園路と選んだ自然エリアへの移動を公式アクセス・園内マップで確認してください。",
    "The station is separate from the park plazas and nature areas. Check official access information and the park map for station exits, paths and your chosen nature area."
  ],
  "spot.hiyodorigoe-forest-park.name": [
    "ひよどりごえ森林公園",
    "Hiyodorigoe Forest Park"
  ],
  "spot.hiyodorigoe-forest-park.description": [
    "自然林と遊歩道、展望を備える大きな森林公園です。",
    "A large forest park with natural woodland, walking paths and viewpoints."
  ],
  "spot.hiyodorigoe-forest-park.area": [
    "神戸市北区・長田区",
    "Kita / Nagata Wards, Kobe"
  ],
  "spot.hiyodorigoe-forest-park.access": [
    "北園のひよどり台メイン出入口は公式マップで確認してください。南園の眺望エリアへは橋を経由する別の移動が必要です。近隣の公園・墓園とは別です。",
    "Check the official map for the Hiyodoridai main entrance in the north park. The south park viewpoint requires separate travel across a bridge. Nearby parks and the cemetery are separate."
  ],
  "spot.okusuma-park.name": [
    "奥須磨公園",
    "Okusuma Park"
  ],
  "spot.okusuma-park.description": [
    "池、小川、芝生広場を備える須磨の総合公園です。",
    "A park in Suma with ponds, streams and lawns."
  ],
  "spot.okusuma-park.area": [
    "神戸市須磨区",
    "Suma Ward, Kobe"
  ],
  "spot.okusuma-park.access": [
    "奥須磨公園前バス停側の公園入口と、池・芝生広場までの道は公式アクセス情報で確認してください。池ごとに園内移動が必要です。",
    "Check official information for the entrance near the Okusuma Koen-mae bus stop and paths to ponds and lawns. Travel within the park is needed between ponds."
  ],
  "spot.kabutoyama-forest-park.name": [
    "兵庫県立甲山森林公園",
    "Hyogo Prefectural Kabutoyama Forest Park"
  ],
  "spot.kabutoyama-forest-park.description": [
    "甲山の山麓に広がる森林公園です。",
    "A forest park at the foot of Mount Kabutoyama."
  ],
  "spot.kabutoyama-forest-park.area": [
    "西宮市",
    "Nishinomiya"
  ],
  "spot.kabutoyama-forest-park.access": [
    "正面入口とパークセンター、他の入口は別です。池・レストハウス・展望台への園内移動を公式マップで確認してください。山頂への登山は含みません。",
    "The main entrance, park center and other entrances are separate. Use the official map for paths to ponds, the rest house and viewpoint. A summit hike is not included."
  ],
  "spot.shukugawa-riverside-greenway.name": [
    "夙川河川敷緑地",
    "Shukugawa Riverside Greenway"
  ],
  "spot.shukugawa-riverside-greenway.description": [
    "夙川沿いに約4km続く河川敷の都市公園です。",
    "An urban riverside park extending about 4 km along the Shukugawa River."
  ],
  "spot.shukugawa-riverside-greenway.area": [
    "西宮市",
    "Nishinomiya"
  ],
  "spot.shukugawa-riverside-greenway.access": [
    "目的地はこほろぎばし西詰の河川沿いの地点です。河岸への下り口や立ち止まる場所を保証しません。季節の通行案内と河川の状況を確認してください。",
    "The destination is the riverside point at the west end of Kohorogi Bridge. Access down to the riverbank or a place to stop is not guaranteed. Check seasonal passage guidance and river conditions."
  ],
  "spot.shukugawa-riverside-greenway.arrival": [
    "こほろぎばし西詰（公道から歩道橋への接続点）",
    "West end of Kohorogi Bridge (public-road connection to the footbridge)"
  ],
  "activity.area.kobe-forest-botanical-garden.water_observation": [
    "長谷池周辺",
    "Around Hase Pond"
  ],
  "activity.area.kobe-forest-botanical-garden.greenery_observation": [
    "展示館前広場・展示区",
    "Plaza in front of the exhibition hall and display areas"
  ],
  "activity.area.kobe-forest-botanical-garden.tree_observation": [
    "展示館前広場",
    "Plaza in front of the exhibition hall"
  ],
  "activity.area.kobe-forest-botanical-garden.independent_pause": [
    "展示館前広場・長谷池芝生広場",
    "Exhibition-hall plaza and Hase Pond lawn"
  ],
  "activity.area.kobe-forest-botanical-garden.seated_rest": [
    "園内の雑木林に点在するベンチ",
    "Benches scattered through the mixed woodland in the garden"
  ],
  "activity.area.aina-satoyama-park.greenery_observation": [
    "中央園地・棚田ゾーン",
    "Central parkland and terraced-paddy zone"
  ],
  "activity.area.aina-satoyama-park.tree_observation": [
    "森のゾーン",
    "Forest zone"
  ],
  "activity.area.suma-rikyu-park.water_observation": [
    "本園・噴水広場",
    "Main garden fountain plaza"
  ],
  "activity.area.suma-rikyu-park.greenery_observation": [
    "本園・バラ園",
    "Main garden rose garden"
  ],
  "activity.area.suma-rikyu-park.tree_observation": [
    "正門・馬車道周辺と植物園内の樹木展示",
    "Around the main gate and carriage path, and botanical-garden tree displays"
  ],
  "activity.area.suma-rikyu-park.wide_view_observation": [
    "月見台休憩所",
    "Tsukimidai rest area"
  ],
  "activity.area.suma-rikyu-park.independent_pause": [
    "潮見台休憩所",
    "Shiomidai rest area"
  ],
  "activity.area.suma-rikyu-park.seated_rest": [
    "潮見台休憩所",
    "Shiomidai rest area"
  ],
  "activity.area.sorakuen-garden.water_observation": [
    "池泉回遊式庭園の観賞域",
    "Viewing area of the pond stroll garden"
  ],
  "activity.area.sorakuen-garden.greenery_observation": [
    "蘇鉄園・庭園植栽",
    "Cycad garden and garden plantings"
  ],
  "activity.area.sorakuen-garden.tree_observation": [
    "大クスノキ周辺",
    "Around the large camphor tree"
  ],
  "activity.area.nunobiki-herb-garden.greenery_observation": [
    "上部のガーデンエリア",
    "Upper garden area"
  ],
  "activity.area.nunobiki-herb-garden.wide_view_observation": [
    "山頂の展望プラザ",
    "Mountaintop observation plaza"
  ],
  "activity.area.nunobiki-herb-garden.independent_pause": [
    "園内のピクニックテーブル・東屋周辺",
    "Around picnic tables and shelters in the gardens"
  ],
  "activity.area.nunobiki-herb-garden.seated_rest": [
    "園内のピクニックテーブル",
    "Picnic tables in the gardens"
  ],
  "activity.area.nunobiki-falls.water_observation": [
    "布引の滝の公的な観賞エリア",
    "Public viewing area at Nunobiki Falls"
  ],
  "activity.area.nunobiki-falls.greenery_observation": [
    "滝への遊歩道周辺",
    "Around the walking path to the falls"
  ],
  "activity.area.kikuseidai.wide_view_observation": [
    "掬星台の展望広場",
    "Kikuseidai observation plaza"
  ],
  "activity.area.kikuseidai.independent_pause": [
    "掬星台の展望広場",
    "Kikuseidai observation plaza"
  ],
  "activity.area.rokko-alpine-botanical-garden.greenery_observation": [
    "高山・山野草の展示区",
    "Alpine and wildflower display areas"
  ],
  "activity.area.rokko-alpine-botanical-garden.tree_observation": [
    "樹木・紅葉を観賞する園内区画",
    "Garden areas for viewing trees and autumn foliage"
  ],
  "activity.area.rokko-garden-terrace.water_observation": [
    "見晴らしのテラス・デッキからの遠景",
    "Distant views from the observation terrace and deck"
  ],
  "activity.area.rokko-garden-terrace.greenery_observation": [
    "コッテージガーデン",
    "Cottage garden"
  ],
  "activity.area.rokko-garden-terrace.wide_view_observation": [
    "見晴らしのテラス・見晴らしのデッキ",
    "Observation terrace and observation deck"
  ],
  "activity.area.rokko-garden-terrace.independent_pause": [
    "見晴らしのテラス",
    "Observation terrace"
  ],
  "activity.area.rokko-garden-terrace.seated_rest": [
    "階段状の見晴らしのテラス",
    "Stepped observation terrace"
  ],
  "activity.area.sumaura-park.greenery_observation": [
    "山麓の松原・桜の植栽域",
    "Foothill pine grove and cherry-tree plantings"
  ],
  "activity.area.sumaura-park.tree_observation": [
    "松原",
    "Pine grove"
  ],
  "activity.area.azur-maiko.water_observation": [
    "海沿いの公共園路からの眺望",
    "Views from the public seafront path"
  ],
  "activity.area.azur-maiko.greenery_observation": [
    "園内の草花・芝生域",
    "Flower and lawn areas in the park"
  ],
  "activity.area.azur-maiko.tree_observation": [
    "舞子の浜の松の景観域",
    "Pine landscape area at Maiko Beach"
  ],
  "activity.area.azur-maiko.wide_view_observation": [
    "海沿い園路",
    "Seafront path"
  ],
  "activity.area.azur-maiko.independent_pause": [
    "芝生・ピクニック利用域",
    "Lawn and picnic area"
  ],
  "activity.area.maiko-park.water_observation": [
    "海側プロムナード",
    "Seafront promenade"
  ],
  "activity.area.maiko-park.greenery_observation": [
    "芝生広場・松林",
    "Lawn plaza and pine grove"
  ],
  "activity.area.maiko-park.tree_observation": [
    "舞子公園松林",
    "Maiko Park pine grove"
  ],
  "activity.area.maiko-park.wide_view_observation": [
    "海側プロムナード",
    "Seafront promenade"
  ],
  "activity.area.maiko-park.independent_pause": [
    "芝生広場",
    "Lawn plaza"
  ],
  "activity.area.kobe-fruit-flower-park-ozo.water_observation": [
    "園内マップのコイの池の観賞側",
    "Viewing side of the koi pond shown on the park map"
  ],
  "activity.area.kobe-fruit-flower-park-ozo.greenery_observation": [
    "園内の花壇・花の展示域",
    "Flower beds and floral display areas"
  ],
  "activity.area.kobe-fruit-flower-park-ozo.independent_pause": [
    "中央広場・多目的広場",
    "Central and multipurpose plazas"
  ],
  "activity.area.kobe-sports-park.greenery_observation": [
    "コスモスの丘・園内緑地",
    "Cosmos Hill and park green spaces"
  ],
  "activity.area.kobe-sports-park.tree_observation": [
    "桜の道・シェードガーデンの樹木域",
    "Trees along Sakura Path and in the shade garden"
  ],
  "activity.area.kobe-sports-park.independent_pause": [
    "園内の指定休憩所",
    "Designated rest areas in the park"
  ],
  "activity.area.kobe-sports-park.seated_rest": [
    "ベンチ等の設置された園内休憩所",
    "Park rest areas with benches or other seating"
  ],
  "activity.area.hiyodorigoe-forest-park.greenery_observation": [
    "北園の自然林・植栽域",
    "Natural woodland and planted areas of the north park"
  ],
  "activity.area.hiyodorigoe-forest-park.tree_observation": [
    "北園の自然林",
    "Natural woodland of the north park"
  ],
  "activity.area.hiyodorigoe-forest-park.wide_view_observation": [
    "南園ひだまりゾーン・展望域",
    "Hidamari zone and viewpoint area of the south park"
  ],
  "activity.area.okusuma-park.water_observation": [
    "園内の池・小川の観賞域",
    "Pond and stream viewing areas in the park"
  ],
  "activity.area.okusuma-park.greenery_observation": [
    "芝生広場・自然観察域",
    "Lawn plaza and nature-observation area"
  ],
  "activity.area.okusuma-park.independent_pause": [
    "芝生広場",
    "Lawn plaza"
  ],
  "activity.area.kabutoyama-forest-park.water_observation": [
    "自然観察池・なかよし池などの観賞域",
    "Viewing areas at the nature-observation pond, Nakayoshi Pond and similar ponds"
  ],
  "activity.area.kabutoyama-forest-park.greenery_observation": [
    "園内自然観察域・芝生域",
    "Nature-observation and lawn areas"
  ],
  "activity.area.kabutoyama-forest-park.tree_observation": [
    "森林の園路周辺",
    "Around woodland paths"
  ],
  "activity.area.kabutoyama-forest-park.wide_view_observation": [
    "展望台",
    "Observation point"
  ],
  "activity.area.kabutoyama-forest-park.independent_pause": [
    "園内レストハウス（園内移動後）",
    "Park rest house (requires travel within the park)"
  ],
  "activity.area.kabutoyama-forest-park.seated_rest": [
    "園内レストハウス（園内移動後）",
    "Park rest house (requires travel within the park)"
  ],
  "activity.area.shukugawa-riverside-greenway.water_observation": [
    "夙川駅界隈の公共河畔観賞域",
    "Public riverside viewing areas near Shukugawa Station"
  ],
  "activity.area.shukugawa-riverside-greenway.greenery_observation": [
    "駅周辺の河畔植栽域",
    "Riverside plantings near the station"
  ],
  "activity.area.shukugawa-riverside-greenway.tree_observation": [
    "松・桜の河畔並木",
    "Riverside rows of pine and cherry trees"
  ]
};
 const api={spots,messages};root.HealingPathSpotDisplay=api;
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
