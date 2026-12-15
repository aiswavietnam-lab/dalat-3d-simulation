# DALAT 3D SIMULATION v2.9 — Dựng Sâu 34 Hero & 6 Biệt Thự Pháp, Điêu Khắc Thác Blender 5.3, Nắng Xiên/SSAO & Cảnh Quan Ven Hồ (2026-12-15)

## Nâng cấp nổi bật trong v2.9

### 1. Tái dựng chi tiết kiến trúc 3D thực sự cho 34 Hero & 6 Biệt thự Pháp (`scripts/rebuild_detailed_heroes_v29.py`, `scripts/rebuild_6_french_villas_v29.py`)
- **34 công trình Hero Landmark trung tâm (`4.016–8.916` tris, gọn `264.0–614.2 KB`/tòa)**: Loại bỏ các khối hộp trắng thô và thu gọn 4 khách sạn trùng khuôn khổng lồ (`ultra_lm_156`, `160`, `164`, `180` từ `102×82m` / `2.38 MB` về quy mô phố Đà Lạt `34.8–46.8m` / `377–480 KB`); tái dựng đồng bộ **14 Khách sạn Tân Cổ Điển**, **9 Trường học & Bệnh viện** (nổi bật `Tiểu học Phan Như Thạch` bên Hồ Xuân Hương), **6 Nhà thờ / Tu viện / Tòa Giám mục**, **4 Chùa & Tịnh xá** (`Chùa Tâm Ấn` Bảo Tháp Vàng 7 tầng) và **Công viên Yersin (`ultra_lm_52`: tượng đồng `bronze_patina`, 2 chòi lục giác, bỏ sạch cây nón thô)**.
- **6 Biệt thự Pháp `v2.7` (`4.336–5.446` tris / `296.2–379.1 KB`/căn)**: Dựng lại thành 6 mẫu kiến trúc Pháp khác biệt (`Normandy`, `Brittany colombage`, `Savoy chalet`, `Grand Mansard`) với cửa sổ lõm `0.22m`, lá chớp gỗ, kính phản xạ, đèn phòng ấm `2700K` ban đêm, ban công sắt 3D, bồn hoa, cửa sổ Dormer, ống khói gạch và móng đá chẻ bám DEM (`-3.5m`).

### 2. Điêu khắc 4 thác nước bằng Blender 5.3 (`scripts/blender_sculpt_waterfalls_v29.py`)
- Sử dụng **Blender 5.3.0** tái điêu khắc cả 4 ghềnh thác (`Datanla` `29,172` tris, `Cam Ly` `15,826` tris, `Prenn` `18,072` tris, `Voi` `13,484` tris) bằng lưới đá bazan/granit phân tầng hữu cơ + `Vertex Color COLOR_0` linear tối ẩm rêu phong (`Edge Split 36°–38°`, `BVHTree` raycast dòng thác bám khe đá trung tâm + bọt trắng + hồ `water_emerald_plunge_pool`), giữ nguyên cầu gỗ, trà quán và đường trượt Alpine Coaster.
- Đồng bộ cắt gọn mặt phẳng nước cũ đâm xuyên đá trên 4 tệp `assets/water_bodies/water_thac_*.glb`.

### 3. Nâng cấp Ánh sáng Nắng xiên, SSAO, Vi bề mặt Địa hình & Cảnh quan Hồ Xuân Hương (`scripts/upgrade_hxh_lakeside_landscape_v29.py`, `js/*.js`)
- **Ánh sáng & Đồ họa (`js/dalat_world_engine.js`, `js/realtime_renderer.js`, `js/ultra_hd_satellite.js`, `js/pbr_material_library.js`)**: Nắng xiên cao nguyên (`43°`, `azimuth 138°`, `sun_intensity: 2.38`, `exposure: 0.98`) tạo bóng đổ khối rõ rệt không cháy sáng mặt đường; SSAO tiếp xúc (`0.38` Ultra / `0.30` Balanced); shader dòng chảy thác nước bọt trắng `depthWrite=true`; tối ưu `Highland Terrain Micro-Detail V2` chỉ chạy noise `< 520m` để đạt `60 FPS` tuyệt đối.
- **Cảnh quan ven Hồ Xuân Hương**: Nâng cấp `water_ho_xuan_huong.glb` (`23,558` tris) thêm mũ tường kè granite 3D & bó vỉa lối đi bộ; bổ sung `236` trụ đá + `233` nhịp dây xích sắt rèn, `2` chòi ngắm cảnh Pháp (`ul_w3_01`) và `46` bồn hoa Cẩm Tú Cầu 3 sắc – Dã Quỳ đa tầng (`ul_w3_02`).
- Nâng `index.html` lên `?v=20261215b` và `sw.js` lên `dalat-3d-assets-v29`.

### 4. Kiểm định Kép 5/5 Bộ PASS 100% & Ngân sách (`v2.9`)
- **Ngân sách**: Tổng `assets/` **`1.5165 GB`** (`930/930` GLB qua `validate_glb_file`, `0` lỗi, tối đa `8.989 MB`), `api/world-index.json` **`847` GLB** (`0` URL hỏng), `api/atlas-places.json` **`498` địa danh**.
- **`qa_v29_compare_and_audit.py`**: **PASS** (5 cặp đối chiếu `1-1` `v2.7` vs `v2.9` lệch `0.0 px` + 8 góc cận cảnh chi tiết mới đạt **`60–60 FPS`**, `0` lỗi).
- **`qa_v25_gfx_modelfix_ux_audit.py`**, **`qa_streetscape_balcony_v24_audit.py`**, **`golden_suite_12views_audit.py`**, **`qa_v28_full_audit.py`**: Đều **PASS 100%** ở **`60–61 FPS`**, `_rtAllocCount` delta `0`, `0` lỗi JS/Console/HTTP/GL.

---

# DALAT 3D SIMULATION v2.8 — Đồng Bộ 32 Hero Trung Tâm, Đại Tu UI Desktop/Mobile, Đồ Họa Water V7 & Sửa Dứt Điểm Hình Học 3D (2026-12-15)

## Nâng cấp nổi bật trong v2.8

### 1. Đồng bộ dữ liệu mới & mở rộng lên 90 công trình Hero Landmark (`scripts/sync_curated_heroes_v28.py`)
- Kế thừa nền `v2.7` (`f50ac98`: 13 GLB sửa hình học từ Drive, tối ưu DPR/bóng đổ khi tương tác và frame-budgeted commits).
- Lọc & đồng bộ chọn lọc **32 công trình Hero Landmark khu trung tâm & vùng lõi Đà Lạt** từ Drive vào `assets/hero_landmarks_ultra/` (`+18.975 MB`, nâng `hero_landmarks_manifest.json` từ `58 -> 90` mục: Tháp Viễn thông Trần Phú, Trung tâm Hành chính Tỉnh Lâm Đồng, Công viên Yersin, KS Mường Thanh Holiday, Hotel Colline, Saigon Dalat, MerPerle, Saphir, Tòa Giám Mục, Tu viện Mến Thánh Giá, Tu viện Dòng Thánh Phaolô, Viện Nghiên Cứu Hạt Nhân, THPT Chuyên Thăng Long, THPT Bùi Thị Xuân, Chùa Tâm Ấn, Học viện Don Bosco, v.v.).
- Áp dụng đầy đủ cổng kiểm tra: khoảng cách `>= 35m` chống chồng công trình, mặt hồ (`<= 1%`), lòng đường OSM (`<= 12%`), khóa cao độ Copernicus GLO-30 DEM (`skirt <= -3.5m`), rút gọn `name_vi <= 24` ký tự tránh cắt chữ trên nhãn 3D.

### 2. Đại tu dựng hình 3D & vật liệu PBR (`scripts/fix_v27_villas_and_heroes_v28.py`, `scripts/rebuild_waterfalls_natural_v28.py`, `scripts/fix_hxh_robin_samten_v28.py`, `scripts/fix_round2_qa_issues_v28.py`)
- **6 Biệt thự Pháp & 4 công trình `v2.7`**: Phân tách 5 vật liệu PBR chuẩn (`granite_foundation_and_stairs`, `stucco_facade_and_dormers` 6 tông màu, mái Marseille, lan can sắt mỹ thuật, cửa gỗ kính) và sinh `TEXCOORD_0` chuẩn mét `2.8m` cho `fv_dd3_06`, `fv_dd3_07`, `fv_ysn10e_08`, `fv_ysn9e_09` (dịch `28m` giảm lấn đường `21.9% -> 0.88%`), `fv_ysn9e_10`, `fv_ysn_09`, cùng `ultra_lm_63/64/65` và `lm_119`.
- **Đại tu 4 Thác nước (`cliff_thac_{cam_ly,datanla,prenn,voi}`)**: Thay thế hoàn toàn các khối đá tròn lặp đều bằng hệ vách đá bazan/granit góc cạnh sắc nét (`flat-shaded`) xếp tầng giật cấp, khe tối sâu, rêu bám hốc đá, dòng nước đa nhánh chảy tầng bậc và thu gọn vũng hồ chân thác `Plunge_Emerald_Pool` sắc xanh lục-ngọc trầm tự nhiên.
- **Hồ Xuân Hương, Đồi Robin, Tháp Bưu Điện & Samten Hills**: Dọn `5,696` tam giác quả cầu mờ `node_water_lantern_glow_blend` trên `ul_w5_02`, hạ toàn bộ thuyền vịt `ul_w2_03` sát mặt hồ; bổ sung tường kè đá kéo sâu `-6.5m` bám sườn dốc Đồi Robin (`tc_02`); tách `192` tam giác mái khối nhà Bưu điện sang slate xám khỏi sọc đỏ-trắng tháp ăng-ten (`ultra_lm_43`); bổ sung `NORMAL 11/11`, dịu màu bệ đế và kè đá cỏ xanh cho Samten Hills (`ultra_lm_48`).

### 3. Nâng cấp Giao diện (UI/UX) Desktop & Mobile (`index.html`, `css/style.css`, `js/atlas_hud.js`, `js/minimap_hud.js`, `sw.js`)
- **Desktop (`1280×720` – `1920×1080`)**: Thu gọn `.hud-brand` cao `58 px`, nới `#mode-badge` hiển thị trọn `"GLB thực tế (847 tệp)"`, tối ưu `.top-quick-bar` với `overlap = 0 px`, ẩn khối tiện ích Mobile `#mobile-sheet-quick` khỏi Desktop, bổ sung nút thu gọn Radar Minimap (`M`), thanh tọa độ đáy gọn kèm popover hướng dẫn `?` và thanh cuộn mảnh 6px.
- **Mobile (`375×812` & `390×844`)**: Header thu thành 1 dòng `44 px`, ẩn mặc định Radar Minimap, gom đáy màn hình còn đúng 1 dock ngang `52 px` gồm 5 nút chạm `>= 44×44 px` (`Sương mù`, `Đồ họa`, `Tìm`, `Bay`, `Điều khiển`), đưa các tùy chọn phụ vào đầu Bottom Sheet, `scrollWidth == innerWidth`.
- Nâng bộ đệm `index.html` lên `?v=20261215a` và `sw.js` lên `dalat-3d-assets-v28`.

### 4. Nâng cấp Đồ họa Realtime WebGL (`js/realtime_renderer.js`, `js/pbr_material_library.js`, `js/traffic_streamer.js`, `js/tile_streamer.js`, `js/ultra_hd_satellite.js`, `js/dalat_world_engine.js`)
- **Mặt nước V7 khử Moiré**: Kết hợp 3 lớp sóng xoay góc phi trục (`-21° / +37° / +68°`, bước sóng phi bội) cùng suy giảm nhiễu pháp tuyến theo khoảng cách (`180–450m`), giúp mặt Hồ Xuân Hương phẳng mịn ánh gương từ góc cao mà vẫn sống động ven bờ.
- **Cân bằng tán cây ban đêm & chân trời**: Điều tiết `applyFoliageNightBalance` hạ độ rực tím/hồng và `envMapIntensity` tán Phượng tím / Mai anh đào vào ban đêm để hòa hợp ánh đèn phố 2700K; mượt hóa `horizonFade` (`7800–24500m`) với vòm trời và tối ưu `anisotropy`, giữ Zero-Realloc `_rtAllocCount`.

### 5. Chỉ số Ngân sách & Kiểm định Kép Playwright GPU D3D11 (v2.8)
- **Ngân sách & Chỉ mục**: Tổng `assets/` **`1.5171 GB`** (`1,553.52 MB <= 1.54 GB`), `1,283` tệp, **`930` GLB** (`0` lỗi `validate_glb_file`, lớn nhất `8.989 MB`), `api/world-index.json` **`847` GLB** (`0` URL hỏng), `api/atlas-places.json` **`498` địa danh**.
- **`qa_v28_full_audit.py`**: **PASS** (`ui_passed: true` trên `1440×900`, `1280×720`, `375×812`, `390×844`; `14/14` góc 3D đạt **`60 FPS`**, `_rtAllocCount` delta `0`, `0` lỗi JS/Console/HTTP/GL).
- **`qa_v25_gfx_modelfix_ux_audit.py`**: **PASS** (`10/10` góc **`60 FPS`**, `11/11` UX checks, `0` lỗi).
- **`qa_streetscape_balcony_v24_audit.py`**: **PASS** (`12/12` góc **`20–60 FPS`**, `0` lỗi).
- **`golden_suite_12views_audit.py`**: **PASS** (`16/16` góc **`38–61 FPS`** + Atlas UI `Ctrl+K`, Cinema, Mobile Bottom Sheet, `0` lỗi).

---

# DALAT 3D SIMULATION v2.6 — Chuẩn Hóa Vị Trí 1:1 Theo Ảnh Vệ Tinh Google Z18/Z19 & OSM (2026-12-09)

## Nâng cấp nổi bật trong v2.6

### 1. Giải phóng chồng lấn tại tâm Hồ Xuân Hương & Chuẩn hóa 52 Hero Landmarks + Đồi Robin (`scripts/fix_satellite_alignment_landmarks_v26.py`)
- **Xử lý triệt để đống chồng `tourism_complexes` tại `(0,0,0)`**: Gỡ bỏ 6 quần thể trùng lặp (`tc_01`, `tc_06..tc_10`) khỏi `assets/tourism_complexes/`, cập nhật `superseded_tourism_ids` trong `scripts/sync_from_drive.py` và `scripts/audit_urban_plan_vs_satellite.py`, đồng thời đặt lại `tc_02_cap_treo_doi_robin_truc_lam` lên đúng nóc nhà ga cáp treo Đồi Robin (`(-165.0, -1890.0)`, bám DEM `y = 77.03m`).
- **Hiệu chỉnh tọa độ, góc xoay, pivot GLB & cao độ DEM cho 52 Hero Landmarks**: Xác minh trực quan qua Google Satellite Z18/Z19 + OSM + Photon, khử hoàn toàn độ lệch tại các điểm lớn như Đại Bảo Tháp Samten Hills (`d = 9.992m`), Nhà thờ Gỗ Ka Đơn (`d = 3.507m`), Đỉnh Radar Langbiang 1.929m (`d = 3.156m`), Nhà thờ Chi Lăng (`d = 1.621m`), Làng Cù Lần (`d = 1.535m`), Dinh I Bảo Đại (`d = 1.381m`), Cụm Điện gió Cầu Đất (`d = 1.337m`), Thủy điện Ankroet (`d = 1.313m`), Sân vận động Langbiang (`d = 988m`), Thiên Vương Cổ Sát (`d = 972m`), Thiền viện Trúc Lâm (`d = 925m`), Couvent des Oiseaux (`d = 909m`), Học viện Lục quân (`d = 878m`), Nhà thờ Thánh Mẫu (`d = 864m`), Đường hầm Điêu khắc (`d = 813m`), Nhà thờ Du Sinh (`d = 807m`), Lăng Nguyễn Hữu Hào (`d = 778m`), Nhà máy chè Cầu Đất 1927 (`d = 656m`), Phân viện Sinh học (`d = 650m` & xoay `-65°`), Thung lũng Tình Yêu (`d = 622m`), Dinh Tỉnh Trưởng (`d = 606m`), Sân bay Liên Khương (`d = 471m` tách khỏi đường băng), Ga Đà Lạt (`d = 60m` & xoay `-145°` khớp đường ray).

### 2. Căn chỉnh 101 Biệt Thự Pháp theo OSM, đường nhựa 3D & khu nghỉ dưỡng thực địa (`scripts/fix_satellite_alignment_villas_v26.py`)
- Đưa trọn 7 biệt thự `fv_ll_01..07` về đúng các mái ngói cổ khu đồi thông Ana Mandara Villas Dalat trên đường Lê Lai (`d = 514–814m`, `road = 0.0%`), đưa cụm Mercure Dalat Resort (`fv_nd_04..05`, `d = 374–436m`) và Cục Bản đồ (`fv_cb_04..05`, `d = 179m`) về đúng khuôn viên, giải phóng `fv_hb_02` khỏi bùng binh dốc Lê Đại Hành.
- Xử lý sạch `61` biệt thự Pháp từng vi phạm lòng đường/khuôn viên -> **`0 / 101` căn còn lấn đường >= 5%**, `0%` ngập nước, `0%` va chạm Hero, cập nhật đồng bộ `camera_preset` cho `60` biệt thự.

### 3. Dọn nhà dân OSM, nhà vùng ven, cây xanh & đạo cụ ven hồ (`scripts/clean_buildings_vs_satellite_v26.py`)
- **57 ô lõi `osm_true_buildings` (`228` mảnh GLB)**: Tách cụm công trình hoàn chỉnh qua lượng tử hóa đỉnh 3D 3 cm across ALL material primitives; xóa `129.003` cụm nhà vi phạm (`2.442.227` tam giác) đâm xuyên tim đường, ngập nước 3D (`52` tệp `water_bodies`), đè Hero/Villa và xóa sạch `16` cụm nhà infill giả mọc trên thảm cỏ Sân Golf Đồi Cù (`T_E00_N00`).
- **133 ô vùng ven `building_tiles/`**: Kết hợp ảnh vệ tinh JPEG nhúng trong `terrain_real_*.glb`, độ dốc DEM và mặt nạ nước/đường 3D để loại bỏ `187.042` cụm nhà giả mọc giữa rừng thông nguyên sinh & mặt hồ thủy lợi, giữ lại `115.425` cụm nhà dân thật dọc quốc lộ và thung lũng (`2.222.006` tam giác đã lọc).
- **Cây xanh & Đạo cụ ven hồ**: Dọn `13.392 / 2.474.573` cây vi phạm đường/nước/công trình trên `111` tệp `assets/vegetation/instances_T_*.json`, cộng thêm `4.148` cây trên đường băng Sân bay Liên Khương và `28` cây trong lòng SVĐ Langbiang (tổng `17.568` cây); kiểm định `30` đạo cụ ven hồ `curated_lakeside_pass_props.json` (hiệu chỉnh `4` điểm).
- **Đồng bộ chỉ mục & cache**: Chạy `sync_from_drive.py --rebuild-index-only` (`802` GLBs, `306` tiles) và `build_atlas_search_index.py` (`454` địa danh, lọc bỏ `tc_*` trùng lặp, `all_cameras_safe_above_22m = true`); nâng `index.html` lên `?v=20261209a` và `sw.js` lên `dalat-3d-assets-v26`.

### 4. Kết quả Kiểm định Kép & Chỉ số Phát hành v2.6
- **Kiểm định 1 — Ảnh Vệ Tinh Google Z17–Z19**: Xác nhận trực quan trên `T_E00_N00_NW/NE/SW/SE_v26.jpg`, `zoom_osm_buildings_vs_sat_v26.jpg`, `legacy_building_tiles_vs_sat_v26.jpg`, `heroes_refined_16_qa.jpg` và `villas_after_sat_1..4.jpg` (đạt chuẩn 1:1, sạch đống chồng `(0,0,0)` & Sân Golf Đồi Cù).
- **Kiểm định 2 — WebGL 3D Playwright GPU D3D11**:
  - `qa_v26_3d_relocated_sheet.jpg` (`8` góc mới dời): **`0` lỗi**.
  - `qa_v25_gfx_modelfix_ux_audit.py`: **`passed = true`** (`11/11` UX checks, **60–61 FPS**, `0` page/console/HTTP/GL errors).
  - `qa_streetscape_balcony_v24_audit.py`: **`12/12` góc đạt `60 FPS`**, `0` WebGL error.
  - `golden_suite_12views_audit.py`: **`passed = true`** (`16/16` góc + Atlas UI, **54–60 FPS**, `0` lỗi).
- **Ngân sách & Tệp**: Tổng dung lượng `assets/` **`1.492 GB`** (`<= 1.54 GB`), `0` tệp vượt `25 MB`.

---

# DALAT 3D SIMULATION v2.5 — Nâng Cấp Đồ Họa Realtime, Sửa Lỗi Mô Hình 3D & Tối Ưu Thao Tác (2026-12-08)

## Nâng cấp nổi bật trong v2.5

### 1. Sửa lỗi dựng mô hình 3D & Bổ sung chi tiết thực địa
- **Xử lý trùng lặp & va chạm kiến trúc (`scripts/fix_villas_landmarks_v25.py`)**: Xóa biệt thự trùng tọa độ 0.0m (`fv_ch_01`, tổng biệt thự Pháp còn `101` công trình); dời 4 biệt thự va chạm gồm `fv_tp_01` (Hotel Du Parc 15 Trần Phú) sang vị trí sạch tách hẳn khỏi Nhà thờ Chính tòa (Con Gà) để không còn khối nhà trắng xám lấn sát mặt tiền.
- **Đa vật liệu PBR & Chân đế sườn dốc**: Tách đa vật liệu PBR kèm UV mét thực cho 10 biệt thự Pháp từng bị đơn sắc; nâng cao độ/chân đế và kéo dài móng đá chẻ tự nhiên cho các biệt thự nằm trên sườn dốc gắt đường Trần Hưng Đạo.
- **Tinh chỉnh Thác Cam Ly, Thác Datanla & Giao thông đô thị (`scripts/refine_waterfalls_and_props_v25.py`, `scripts/fix_waterfalls_color_and_boxes_v25.py`, `scripts/upgrade_roads_v24_worker.py`)**:
  - Thu gọn các cụm hào quang hoa đăng (`water_lantern_glow_blend`) trên Hồ Xuân Hương, Horizon Coffee và Mê Linh xuống kích thước tinh tế (`<= 0.42m`), tắt hoàn toàn vào ban ngày và chỉ tỏa dịu vào ban đêm.
  - Làm giàu hình học hẻm đá granite rêu Thác Cam Ly (`8.571` tris) và trụ đá bazan Thác Datanla (`33.713` tris), hiệu chỉnh sắc độ rêu ẩm cao nguyên và gỡ bỏ toàn bộ các khối hộp 12-tam-giác thô trùng đè trên 2 thác.
  - Nới hành lang giải phóng vỉa hè tại nút giao (`junc_clear_sw`) cho ô trung tâm `T_E00_N00` và lọc trùng 2 cột đèn giao lộ (`lamps: 8.551`, `tree_pits: 5.059`, `street_trees: 5.059`).

### 2. Nâng cấp Đồ họa Realtime WebGL & Cây PBR (`Zero-Realloc`)
- **Chuyển 100% 5.059 cây xanh vỉa hè sang GLB PBR thật (`js/traffic_streamer.js`, `js/pbr_material_library.js`)**: Tải 3 loài đặc trưng Đà Lạt (`phuong_tim_dalat.glb`, `mai_anh_dao.glb`, `pine_dalat_young.glb`) kết hợp `alphaTest`, shader gió cao nguyên GPU (`pinus|needle|alphamask`) và quầng sáng đèn đường ban đêm (`AdditiveBlending`) tự động bật tắt theo chu kỳ ngày–đêm.
- **Tối ưu hiệu năng Zero-Realloc RenderTarget & Post-Process (`js/realtime_renderer.js`, `js/ultra_hd_satellite.js`)**: Loại bỏ tái cấp phát RenderTarget khi xoay/kéo chuột (`orbit_rt_realloc_delta = 0`), nâng SSAO lên 12-tap sắc nét dưới gầm ban công/bờ kè, bổ sung vi hạt địa hình `< 260m` trên nền vệ tinh UHD và hiệu ứng mặt nước `dalat_realtime_water_v6`.
- **Nhãn địa danh 3D thông minh (`js/tile_streamer.js`)**: Tự đo chiều rộng chữ (`ctx.measureText`) chống cắt ký tự, tự ẩn khi nhìn quá gần (`< 45m`) hoặc quá xa (`> 2600m`), hỗ trợ bật/tắt nhanh bằng phím `L`.

### 3. Tối ưu Thao tác & Điều hướng UX (`js/dalat_world_engine.js`, `js/sketchup_controls.js`, `css/style.css`, `index.html`, `sw.js`)
- Thêm **Smooth Damping** cho Orbit/Pan/Zoom-to-Cursor, **Double-Click** bay thẳng tới bề mặt công trình, tốc độ bay WASD/phím mũi tên **thích nghi theo độ cao AGL**, và **chống chui đất 2 miền đồi/thung lũng** (`clampCameraAboveGround` giữ tối thiểu `>= 1.5m–1.65m` trên đồi và vẫn cho phép hạ âm thung lũng Tuyền Lâm/Datanla `y < 0`).
- Bổ sung **Chế độ Dạo bộ đường phố (`V`, `+1.75m` ngang tầm mắt)**, **La bàn Bắc–Nam xoay trực tiếp (click để quay về hướng Bắc)** và **bật/tắt nhãn địa danh (`L`)**.
- Khắc phục triệt để 2 lỗi đồng bộ chế độ SketchUp: tự khôi phục `camera.up = (0, 1, 0)` (kèm chống gimbal lock) khi thoát khỏi Top/Bottom View về Mặc định, và tách biến thể vật liệu `InstancedMesh` theo `instanceColor` trong Monochrome/Wireframe/HiddenLine để đạt 0 lỗi WebGL.

### 4. Kết quả Kiểm định & Chỉ số Phát hành
- **Thống kê kho mô hình**: `808` tệp GLB hợp lệ trên `305` ô Tile 3D, `0` lỗi `validate_glb_file`, `0` đường dẫn hỏng, tổng dung lượng `assets/` `1.5055 GB` (`<= 1.54 GB`).
- **Kiểm định tổng hợp UX & 10 góc cận cảnh (`scripts/qa_v25_gfx_modelfix_ux_audit.py`)**: `passed = true` (**11/11** bài test UX đạt), **60–60 FPS** trên Desktop `1440x900` và Mobile `390x844`, `0` lỗi page/console/HTTP/WebGL.
- **Kiểm định không thoái lui**: `qa_streetscape_balcony_v24_audit.py` (`12/12` góc 60 FPS, `0` lỗi) và `golden_suite_12views_audit.py` (`16/16` góc 59–61 FPS, `0` lỗi) đều PASS 100%.

---

# DALAT 3D SIMULATION v2.4 — Ghi Chú Phát Hành Chính Thức (Ban Công 4 Hệ PBR & Hạ Tầng 33 Ô Đường Phố, Vỉa Hè, Cây Xanh, Thiết Bị Giao Thông)

- **Ngày đóng gói**: 08/12/2026
- **Quy mô xử lý song song**: Điều phối **20 nhóm tác vụ song song** (`Shards 01–18` dựng hình & đường phố, `Shard 19` renderer `InstancedMesh`, `Shard 20` kiểm định QA) nâng cấp chiều sâu kiến trúc từng công trình lên chi tiết ban công/lan can và hoàn thiện hạ tầng giao thông đô thị trên **33 ô** trung tâm & cửa ngõ.
- **Hạng mục nâng cấp chính**:
  - **Ban công & 4 hệ lan can PBR trên 190/190 ô nhà dân & 102 Biệt Thự Pháp**:
    + Sinh bổ sung 9 tệp texture lan can PBR xuyên thấu (`assets/pbr/dalat_railing_{balustrade,wood_slat,glass_steel}_{albedo.png,normal.jpg,rough.jpg}`, `alphaTest: 0.42`, nâng tổng lên **40 tệp PBR kiến trúc**), phối hợp cùng lan can sắt mỹ thuật (`dalat_balcony_railing`).
    + Nâng cấp toàn diện `190` ô nhà dân (`57` ô lõi + `133` ô vùng ven) với sàn ban công dày `0.18m`, công-xôn vát chéo 3D, trụ góc & tay vịn trên 3D, khung cửa đôi ra ban công, biến thể ban công góc L & ban công Pháp (`Juliet`), sân thượng lan can thoáng kèm giàn lam gỗ `Pergola`, và bồn hoa 2 lớp (chậu đất nung + tán lá + hoa hồng/cẩm tú cầu); dọn bỏ các khối nhựa mờ lớn trùm lên ngã tư nội đô (Ngã 5 Đại Học, Phan Đình Phùng).
    + Nâng cấp `102/102` Biệt Thự Pháp (`assets/french_villas/fv_*.glb`): bổ sung `TEXCOORD_0` chuẩn mét `2.8m` cho `1.022` lưới primitive, tay vịn 3D và `1.288` chậu hoa trên cụm `wrought_iron_balconies_3d`.
  - **Mở rộng 33 ô đường bộ PBR, Vỉa hè, Bồn cây, Vạch kẻ đường & Thiết bị giao thông**:
    + Mở rộng từ `25` lên **`33` ô đường bộ PBR** (`9` `RING_0` + `16` `RING_1` + `8` ô cửa ngõ mới Lạc Dương, Tà Nung, Trại Mát – Cầu Đất), bổ sung **bó vỉa sơn Đỏ–Trắng `Mat_Curb_RedWhite_Warning`**, vỉa hè nội đô thụt gọn khỏi lòng nút giao `7.5m` (0% vệt vỉa hè/bó vỉa đâm ngang ngã tư), dốc hạ vỉa, dải phân cách giữa (`>= 13.5m`), vạch ngựa vằn 2 đầu, vạch dừng `0.42m`, mũi tên chỉ hướng và gờ giảm tốc vàng.
    + Hợp nhất `api/road-sidewalk-props.json` (`0.676 MB`) & `js/traffic_streamer.js` (`31` GPU `InstancedMesh`): **`8.553`** đèn đường, **`5.060`** bồn cây granite & cây xanh vỉa hè 3 loài đa cụm tán tự nhiên có `vertexColors` (Phượng tím, Mai anh đào, Thông 3 lá tỉa cao), **`313`** chậu hoa vỉa hè, **`272`** ghế gỗ công viên, **`85`** cụm đèn tín hiệu giao thông cần vươn tự chuyển pha Đỏ–Vàng–Xanh chu kỳ `16s`, **`301`** biển báo QCVN 41 bằng `CanvasTexture`, **`2.587`** thanh hộ lan đèo dốc, **`329`** trụ bollard và mở rộng **`135`** tuyến giao thông (`api/road-traffic-routes.json`).
- **Ngân sách & Hiệu năng WebGL**:
  - `api/world-index.json`: **`809` GLBs**, `305` tile, `roads_infrastructure=33`, `building_tiles=361`, **`0` URL hỏng** (`1.059/1.059` hợp lệ).
  - Tổng dung lượng `assets/`: **`1.5043 GB`** (`<= 1.54 GB`), GLB lớn nhất **`9.043 MB`** (`0` tệp vượt `25 MB`).
  - Kiểm định Playwright 2 vòng thực tế đạt **PASS 100%** trên **12 góc đường phố/ban công** (gồm 3 cửa ngõ mới + Mobile `390×844` ở **`60 FPS`**) và **16 góc chuẩn vàng + Atlas UI** (**`60 FPS`**), **`0` lỗi JS/Console/HTTP/WebGL**.

---

# DALAT 3D SIMULATION v2.3 — Ghi Chú Phát Hành Chính Thức (Phủ Kín 190 Ô Nhà Dân 6 Phong Cách PBR Toàn Đà Lạt)

- **Ngày đóng gói**: 04/12/2026
- **Quy mô xử lý song song**: Điều phối **20 nhóm tác vụ song song** (Shards 01–19 dựng hình, Shard 20 kiểm định thị giác) nâng cấp toàn diện **190/190 ô nhà dân** toàn thành phố Đà Lạt và vùng phụ cận (`57` ô lõi đô thị `osm_true_buildings` + `133` ô vùng ven `building_tiles`).
- **Hạng mục nâng cấp chính**:
  - **6 phong cách mặt đứng PBR 3×3 (`1024×1024`)**: Bổ sung 3 bộ vật liệu mới (`facade_terracotta_brick`, `facade_pastel_rose`, `facade_pine_chalet`) cùng bộ kênh Albedo/Normal/Roughness/Emissive mới, đăng ký đầy đủ vào `js/pbr_material_library.js` giữ nguyên màu sắc thật (`preserveAlbedoColor: true`) và bảo toàn tọa độ UV kiến trúc (`^Dalat_Arch_`).
  - **Nâng cấp chi tiết 57 ô lõi (`70.552` căn nhà, `5.065.705` tam giác)**: Phân tách 228 mảnh GLB (`_Q1..Q4`), tăng mật độ lấp đầy nhà phố bám đường ở vùng lõi (`+8.745` căn mới, gồm `+850` căn tại `T_E00_N00`), bổ sung bồn hoa cây xanh ban công, cột gỗ đỡ mái hiên trệt, tường rào đá thấp trước sân biệt thự và dọn tự động `2.614` cây xanh xuyên mái.
  - **Nâng cấp triệt để 133 ô vùng ven `building_tiles` (`68.471` căn nhà, `3.580.754` tam giác)**: Thay thế toàn bộ hộp màu trơn cũ tại Lạc Dương, Tà Nung, Nam Ban, Cầu Đất, Xuân Trường, Đức Trọng, Đơn Dương bằng kiến trúc Đà Lạt 6 phong cách chuẩn mét thực (UV khớp từng tầng/gian, đầu hồi đặc không cắt cửa sổ, mái dốc có diềm & bề dày thật, móng đá chẻ bám Copernicus GLO-30 DEM, ban công tầng 2 và bảo toàn nguyên vẹn `133` cụm nhà kính).
  - **Ngân sách & Hiệu năng WebGL**: Tổng `139.023` căn nhà chi tiết trên toàn bộ `190` ô, không có tệp GLB đơn lẻ vượt `25 MB` (lớn nhất `9.473 MB`), tổng dung lượng `assets/` gọn ở mức `1.3365 GB`. Kiểm định Playwright 12 góc nhà dân (8 trung tâm + 4 vùng ven `53–60 FPS`) và 16 góc chuẩn vàng + UI Atlas (`55–60 FPS`) đều đạt **0 lỗi**.

---

# DALAT 3D SIMULATION v2.2 — Ghi Chú Phát Hành Chính Thức (Kiến Trúc Nhà Dân Chi Tiết & Đô Thị Phố Dốc)

- **Ngày đóng gói**: 04/12/2026
- **Gốc tọa độ chuẩn**: Hồ Xuân Hương (`LAT 11.940419°N`, `LON 108.445259°E`, cao độ mặt nước `1478.0m MSL`), toàn bộ địa hình & công trình bám sát dữ liệu cao độ vệ tinh ESA Copernicus GLO-30.
- **Trạng thái kiểm định**: Đạt **16/16** góc nhìn chuẩn vàng + **4/4** góc cận cảnh khu dân cư (Desktop `1440×900` & Mobile `390×844`) ở **56–60 FPS**, **0 lỗi JavaScript**, **0 lỗi mạng**, **0 lỗi đồ họa WebGL**; kho tài nguyên gọn nhẹ còn **`1.2183 GB`**.

---

## Điểm Nổi Bật Của Phiên Bản `v2.2`

1. **Tái Dựng 69.306 Công Trình Nhà Dân Với Kiến Trúc Phố Núi Chi Tiết (`228` mảnh `osm_true_buildings`)**
   - Thay thế hoàn toàn các khối hộp đơn điệu dán cửa sổ kéo giãn bằng **6 mẫu hình kiến trúc Đà Lạt**: nhà phố thương mại (`shophouse`), nhà phố mái ngói 2 dốc (`townhouse_gable`), biệt thự đồi chữ L (`villa_l_wing`), biệt thự Pháp mái Mansard 2 độ dốc (`villa_mansard`), khách sạn sân thượng có lan can sê-nô (`hotel_parapet`), và nhà vườn sườn dốc (`hillside_bungalow`).
   - Đầy đủ chi tiết hình khối 3D: móng đá chẻ taluy vát loe + bậc tam cấp đá, tầng trệt cửa tiệm cafe/cửa hàng & mái đón nhô `0.92m`, ban công nhô `0.88m` kèm lan can sắt mỹ thuật tay vịn gỗ nhìn xuyên thấu (`alphaTest`), gờ phào chỉ phân tầng, diềm mái thật nhô `0.36–0.48m`, tường đầu hồi tam giác & hông sát vách đặc sạch sẽ, cửa sổ áp mái (`Dormer`), ống khói đá/gạch, tum cầu thang sân thượng, bồn nước Inox và tấm thu nhiệt mặt trời.

2. **Bộ 19 Texture Mặt Đứng PBR Chuẩn Mét Thực & Lấp Đầy `+7.499` Nhà Phố Bám Đường**
   - Sinh 3 bộ mặt đứng 3 tầng × 3 gian (`9.6m × 9.9m`), mặt tiền tầng trệt (`9.6m × 3.8m`) và lan can ban công kèm Normal Map, Roughness Map phản xạ bầu trời lên kính và Emissive Map ánh sáng đèn phòng 2700K biến thiên sáng/tắt tự nhiên khi về đêm (`assets/pbr/dalat_*`).
   - Phủ đồng bộ UV chuẩn mét thực lên cả `133` tệp nhà dân vùng ven (`building_tiles`).
   - Chia lô các dãy nhà dài và bổ sung **`+7.499`** căn nhà phố quay mặt tiền thẳng ra đường trên `25` ô trung tâm `RING_0 + RING_1`, đồng thời lọc ảnh vệ tinh tránh hoàn toàn hồ, đường, 193 di tích/biệt thự, Đồi Cù, Vườn Hoa TP & rừng thông xanh; dọn sạch `2.339` cây thông mọc lấn mái.

3. **Sửa Lỗi Thủy Văn Suối Cam Ly & Giảm Hơn 319 MB Dung Lượng Gói**
   - Cắt bỏ `604` tam giác đoạn cống ngầm nổi lơ lửng (`x > -1550m`) của `water_suoi_cam_ly.glb` chắn trước Chợ Đà Lạt – Khu Hòa Bình.
   - Gỡ bỏ `142 MB` ảnh Atlas nhúng trùng lặp khỏi `228` tệp GLB nhà dân và dùng chung bộ texture PBR nhẹ trên `DalatPbrMaterialLibrary`, giúp tổng dung lượng `assets/` giảm từ `1.5299 GB` xuống **`1.2183 GB`** (`-319 MB`).

---

# DALAT 3D SIMULATION v2.1 — Ghi Chú Phát Hành Chính Thức (Hoàn Tất Wave 1 → Wave 6)

- **Ngày đóng gói**: 04/12/2026
- **Gốc tọa độ chuẩn**: Hồ Xuân Hương (`LAT 11.940419°N`, `LON 108.445259°E`, cao độ mặt nước `1478.0m MSL`), toàn bộ địa hình & công trình bám sát dữ liệu cao độ vệ tinh ESA Copernicus GLO-30.
- **Trạng thái kiểm định**: Đạt **16/16** góc nhìn chuẩn vàng (Desktop `1440×900` & Mobile `390×844`) ở **57–61 FPS**, vượt qua kiểm thử giao diện Architectural Atlas (`Ctrl+K`, chế độ Cinema, Mobile Bottom Sheet), **0 lỗi JavaScript**, **0 lỗi mạng**, **0 lỗi đồ họa WebGL**.

---

## 1. Toàn Bộ Nâng Cấp Hoàn Thiện Trong Phiên Bản `v2.1`

1. **Đồ họa Realtime WebGL & Khí quyển Đà Lạt (`Wave 1` + Tối ưu GPU VRAM)**
   - Khử răng cưa MSAA 4x + HDR + FXAA 3.11 + Dual Kawase Bloom 3-mip + SSAO Lite (`DepthTexture`) + Sương mù thung lũng theo độ cao và thanh trượt quỹ đạo Mặt trời `05:00–23:00`.
   - Bổ sung bộ khử trùng lặp vật liệu & texture dùng chung (`sharedNamedMatPool`) cùng dọn hàng đợi tải theo khoảng cách camera, triệt tiêu hoàn toàn nguy cơ tràn VRAM khi bay xuyên vùng qua nhiều ô tile.

2. **52 Biểu tượng Ultra-LOD0, 102 Biệt thự Pháp & 21 Ô PBR 4 Mảnh (`Wave 2 & Wave 3`)**
   - Hoàn thiện **52/52 (100%)** công trình biểu tượng chi tiết cao, khôi phục Hoa Dã Quỳ & Nụ Atiso Quảng trường Lâm Viên, dọn sạch khối hộp đè lấp.
   - Dựng mới **`2,290`** cụm nhà kính Đông/Tây Đà Lạt rực sáng ánh vàng ấm 2700K ban đêm; tách PBR 4 mảnh cho toàn bộ 21 ô trung tâm còn lại.

3. **Rừng Thông 18 Loài, Đường Phố Ring 1, 54 Hồ & Thác Nước Động (`Wave 4`)**
   - Tối ưu 18 loài cây qua Blender 5.3, lọc bỏ `42,419` cây mọc lấn hồ/đường/nhà.
   - Dựng 16 ô đường nhựa PBR 3D Ring 1 (`25` ô đường chính, `87` tuyến giao thông), loại bỏ toàn bộ spline đèo bay lơ lửng.
   - **Thủy văn & Thác PBR (`W4_T3`)**: Căn chỉnh toàn bộ 52 tệp hồ/suối/thác trong `assets/water_bodies/` và 2 cụm thác có sẵn (`Datanla`, `Prenn`) bám khít lưới địa hình Copernicus GLO-30 thực địa (`Hồ Tuyền Lâm +3.83m`, `Datanla +64.23m`, `Prenn -19.21m`, `Cam Ly +55.83m`), dựng mới 2 quần thể vách đá thác PBR (`Thác Cam Ly` 4.488 tris & `Thác Voi Liêng Rơwoa` 4.484 tris) kèm shader dòng chảy thác & bọt trắng chuyển động trên GPU.

4. **Địa Hình Liền Mép, Căn Chỉnh Vùng Ven, Đạo Cụ & Giao Diện Architectural Atlas (`Wave 5`)**
   - **Hòa sắc 117 ô địa hình (`W5_T1`)**: Cân bằng màu biên toàn bộ 207 cặp ranh giới (`max edge RGB diff` giảm từ `14.81` xuống **`5.27`**), đạt `117/117` chuẩn JPEG `4:4:4` và `0.0000m` khe hở hình học.
   - **Giải cứu công trình vùng ven & Ring 3 (`W5_T2`)**: Căn chỉnh lại 41 ô `buildings_T_E*` (`32,516` cụm nhà), 69/69 ô `buildings_T_W*` (`0` nhà bay), 20/20 cụm quận `ring3_districts_ultra`, 4 cụm `urban_life_props`, và bố cục **30 đạo cụ** chọn lọc quanh Hồ Xuân Hương, Hồ Tuyền Lâm, Chợ Đêm, Đèo Prenn/Tà Nung và Cầu Đất.
   - **Giao diện Architectural Atlas (`W5_T3`)**: Nâng cấp 26 icon SVG nét mảnh, thanh Tab gọn, hộp thoại tìm kiếm nhanh **`Ctrl+K` cho 463 địa danh** không dấu/có dấu Tiếng Việt, chế độ **Cinema (`H`)**, xuất **ảnh chụp 4K PNG (`3840×2160`, phím `P`)**, và **Bottom Sheet** vuốt chạm trên điện thoại.

5. **Tối Ưu Dung Lượng & Kiểm Định 16 Góc Vàng (`Wave 6`)**
   - Tổng kho `assets/`: **`1.5299 GB`** (`884` tệp `.glb`, tệp lớn nhất `9.47 MB`), **`1,031`** đường dẫn tài nguyên trong `api/world-index.json` đạt **`0` lỗi hỏng**, **`9/9`** mô-đun JavaScript hợp lệ.

---

## 2. Hướng Dẫn Sử Dụng

- **Xem trực tiếp trên Web Live**: https://aiswavietnam-lab.github.io/dalat-3d-simulation/
- **Chạy Offline 1-Click tại máy**: Nhấp đúp [RUN_LOCAL_VIEWER.cmd](RUN_LOCAL_VIEWER.cmd) (`http://127.0.0.1:8088/`).
- **Đồng bộ & Đẩy bản mới lên GitHub**: Nhấp đúp [PUSH_ALL_TO_GITHUB.cmd](PUSH_ALL_TO_GITHUB.cmd).
