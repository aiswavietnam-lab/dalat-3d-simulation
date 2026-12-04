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
