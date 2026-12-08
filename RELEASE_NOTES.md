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
