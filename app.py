import streamlit as st
import gpxpy
import pandas as pd
import numpy as np
from geopy.distance import geodesic
import math

# 1. ページの設定
st.set_page_config(page_title="3S Analyzer Pro v4.2", layout="centered")

# 進行方向を計算する関数
def calculate_bearing(p1, p2):
    lat1, lon1 = math.radians(p1.latitude), math.radians(p1.longitude)
    lat2, lon2 = math.radians(p2.latitude), math.radians(p2.longitude)
    diffLong = math.radians(p2.longitude - p1.longitude)
    x = math.sin(diffLong) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - (math.sin(lat1) * math.cos(lat2) * math.cos(diffLong))
    return (math.degrees(math.atan2(x, y)) + 360) % 360

# メインの計算関数
def calculate_3s(gpx_file, wind_speed, wind_deg, ref_gradients, ref_speeds):
    try:
        gpx = gpxpy.parse(gpx_file)
    except:
        return "GPXの読み込みに失敗しました。"

    data = []
    total_dist_km = 0
    for track in gpx.tracks:
        for segment in track.segments:
            for i in range(1, len(segment.points)):
                p1, p2 = segment.points[i-1], segment.points[i]
                dist = geodesic((p1.latitude, p1.longitude), (p2.latitude, p2.longitude)).meters
                if dist < 1.0: continue
                
                total_dist_km += dist / 1000
                
                # 時刻がない場合は平均25km/hで仮計算(image_80f6e9のエラー対策)
                if p1.time and p2.time:
                    delta_t = (p2.time - p1.time).total_seconds()
                else:
                    delta_t = dist / (25 / 3.6)

                if delta_t <= 0: continue
                
                speed_ground = (dist / delta_t) * 3.6
                if speed_ground > 120.0: continue 

                # 風の補正
                bearing = calculate_bearing(p1, p2)
                angle_diff = (wind_deg - bearing + 180) % 360
                wind_vector = wind_speed * 3.6 * math.cos(math.radians(angle_diff))
                airspeed = max(speed_ground - wind_vector, 5.0)
                
                # 勾配の計算
                ele_gain = p2.elevation - p1.elevation if (p1.elevation is not None and p2.elevation is not None) else 0
                grad = max(min((ele_gain / dist) * 100, 20), -20)
                
                data.append({'airspeed': airspeed, 'grad': grad, 'dt': delta_t})

    df = pd.DataFrame(data)
    if df.empty: return "データが空です。"
    
    df['ref_s'] = np.interp(df['grad'], ref_gradients, ref_speeds)
    df['intensity'] = df['airspeed'] / df['ref_s']
    total_3s = ((df['intensity']**2) * df['dt']).sum() / 36.0
    
    return {
        "score": total_3s,
        "avg_int": df['intensity'].mean(),
        "time_min": df['dt'].sum() / 60,
        "distance": total_dist_km
    }

# --- UI部分 ---
st.sidebar.header("⚙️ 基準速度の設定")
l2_speed = st.sidebar.number_input("平地の巡航速度(L2) km/h", value=25.0, step=0.5)

# L2から基準速度を自動計算
limit_0 = l2_speed / 0.8
auto_vals = {
    -20: round(limit_0 * 2.0, 1), -10: round(limit_0 * 1.8, 1), -5: round(limit_0 * 1.4, 1),
    0: round(limit_0 * 1.0, 1), 5: round(limit_0 * 0.6, 1), 10: round(limit_0 * 0.35, 1), 20: round(limit_0 * 0.15, 1)
}

st.sidebar.write("各勾配の限界速度(微調整可)")
ref_gradients = [-20, -10, -5, 0, 5, 10, 20]
final_ref_speeds = []
for g in ref_gradients:
    val = st.sidebar.number_input(f"{g}% 勾配", value=auto_vals[g], step=0.5)
    final_ref_speeds.append(val)

st.sidebar.divider()
w_speed = st.sidebar.slider("風速 (m/s)", 0.0, 15.0, 0.0)
w_deg = st.sidebar.selectbox("風向き(吹いてくる方)", options=[0, 90, 180, 270], format_func=lambda x: {0:"北", 90:"東", 180:"南", 270:"西"}[x])

st.title("📈 3S Analyzer Pro")
uploaded_file = st.file_uploader("GPXファイルをアップロード", type=["gpx"])

if uploaded_file:
    res = calculate_3s(uploaded_file, w_speed, w_deg, ref_gradients, final_ref_speeds)
    
    if isinstance(res, dict):
        # image_8344beのエラー箇所(sss_km)付近を特に慎重に記述
        score = res['score']
        t_min = res['time_min']
        dist = res['distance']
        
        # 指標の計算
        sss_h = score / (t_min / 60) if t_min > 0 else 0
        sss_km = score / dist if dist > 0 else 0
        
        # 画面表示
        c1, c2, c3 = st.columns(3)
        c1.metric("合計 3S", f"{score:.1f}")
        c2.metric("3S / h", f"{sss_h:.1f}")
        c3.metric("3S / km", f"{sss_km:.2f}")

        st.divider()
        st.subheader("🏁 ライド評価")
        if sss_h >= 150: st.error("🚀 レベル5：限界突破。")
        elif sss_h >= 110: st.warning("🔥 レベル4：高強度。")
        elif sss_h >= 70: st.success("⚡ レベル3：中強度。")
        elif sss_h >= 40: st.info("🍀 レベル2：低強度。")
        else: st.write("💤 レベル1：回復。")
        
        st.write(f"距離: **{dist:.1f} km** | 平均強度: **{res['avg_int']:.2f}** | 時間: **{t_min:.1f} 分**")
    else:
        st.error(res)