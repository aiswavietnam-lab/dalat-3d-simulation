# DALAT 3D SIMULATION v2.0 — Ghi Chú Phát Hành Chính Thức

- **Ngày đóng gói**: 04/12/2026
- **Gốc tọa độ chuẩn**: Hồ Xuân Hương (`LAT 11.940419°N`, `LON 108.445259°E`, cao độ mặt nước `1478.0m MSL`), toàn bộ địa hình & công trình bám sát dữ liệu cao độ vệ tinh ESA Copernicus GLO-30.
- **Trạng thái kiểm định**: Đạt **13/13** góc nhìn chuẩn vàng (Desktop `1440×900` & Mobile `390×844`) ở **60 FPS**, **0 lỗi JavaScript**, **0 lỗi mạng**, **0 lỗi đồ họa WebGL**.

---

## 1. Những Nâng Cấp Trọng Tâm (Từ Baseline `1417282` lên `v2.0`)

1. **Đồ họa Thời gian thực & Khí quyển Đà Lạt (`Wave 1`)**
   - Bổ sung khử răng cưa đa mẫu kết hợp làm mịn hậu kỳ, đổ sáng HDR mềm mại và tông màu điện ảnh theo từng khung giờ.
   - Tái tạo sương mù tích tụ dưới thung lũng Hồ Xuân Hương theo độ cao thực địa (`early_mist`), ráng chiều hoàng hôn (`sunset_lake`), nắng cao nguyên (`highland_noon`) và ánh đèn phố núi ban đêm (`mountain_night`), kèm thanh trượt quỹ đạo Mặt trời `05:00–23:00`.
   - Nâng cấp mặt nước hồ thế hệ mới xóa sạch vệt sọc ban đêm, tăng độ sắc nét bóng đổ cận cảnh và chiều sâu tiếp xúc giữa công trình với mặt đất.

2. **Kiến trúc Biểu tượng & Di sản Pháp (`Wave 2`)**
   - Hoàn thiện **52/52 (100%)** công trình biểu tượng chi tiết cao (`hero_landmarks_ultra`): khôi phục trọn vẹn Nụ Atiso & Hoa Dã Quỳ (Quảng trường Lâm Viên), Chợ Đà Lạt, Nhà thờ Con Gà, Nhà Ga Đà Lạt, Trường Cao đẳng Sư phạm Đà Lạt (Lycée Yersin), Nhà hàng Thủy Tạ, Thiền viện Trúc Lâm, Khu Hòa Bình, Sân vận động Đà Lạt, Kinh luân Samten Hills, Nhà thờ Ka Đơn...
   - Dọn bỏ `1,201` khối nhà hộp thô đè lấp lên các điểm di tích, căn chỉnh lại cao độ nền cho nhóm biệt thự Pháp Trần Hưng Đạo và 7 quần thể du lịch.

3. **Nhà dân PBR 4 Mảnh & Thung lũng Nhà kính Đêm (`Wave 3`)**
   - Nâng cấp toàn bộ **21 ô** nhà dân còn lại sang cấu trúc vật liệu PBR 4 mảnh (`_Q1..Q4.glb`) bám địa hình Copernicus DEM.
   - Giải cứu độ cao cho khu nông nghiệp `agri_w1` và dựng mới **`2,290`** cụm nhà kính (`1,585` cụm khu Đông Thái Phiên – Trại Mát & `705` cụm khu Tây Vạn Thành – Tà Nung) rực sáng ánh vàng ấm 2700K khi về đêm.

4. **Rừng Thông, Thực vật & Đường phố Ring 1 (`Wave 4`)**
   - Tối ưu **18 loài cây** tiêu chuẩn (`foliage_pbr_ultra`) qua Blender 5.3 làm mượt tán lá và lọc sạch `42,419` cây mọc lấn mặt hồ, lòng đường, công trình.
   - Dựng mới **16 ô** đường nhựa 3D Ring 1 (`osm_real_roads_T_*.glb`) bám khít địa hình, nâng tổng mạng đường chính lên 25 ô kèm **87 tuyến** giao thông, đồng thời loại bỏ hoàn toàn các đoạn đường đèo spline cũ bay lơ lửng tại Trúc Lâm, Đèo Prenn Nam và Tà Nung.

5. **Tối ưu Dung lượng & Đóng gói Sạch (`Release Clean`)**
   - Sao lưu an toàn lên Google Drive cục bộ và dọn sạch **261 tệp 3D cũ / bị cách ly** (`231.75 MB`), đưa tổng dung lượng kho `assets/` từ `1.745 GB` xuống còn **`1.5188 GB`** (`882` tệp `.glb`, tệp lớn nhất chỉ `9.47 MB`), đảm bảo **0 đường dẫn hỏng** trên toàn bộ `1,020` tài nguyên được chỉ mục.

---

## 2. Hướng Dẫn Chạy & Đẩy Bản Live

- **Chạy Offline 1-Click tại máy**: Nhấp đúp [RUN_LOCAL_VIEWER.cmd](RUN_LOCAL_VIEWER.cmd) — hệ thống tự khởi chạy máy chủ cục bộ tại `http://127.0.0.1:8088/` và mở ngay trình duyệt web mặc định.
- **Đẩy lên GitHub Pages Live**: Nhấp đúp [PUSH_ALL_TO_GITHUB.cmd](PUSH_ALL_TO_GITHUB.cmd) để đồng bộ rebase an toàn và đẩy các commit cục bộ lên nhánh `main` cho trang web chính thức `https://aiswavietnam-lab.github.io/dalat-3d-simulation/`.
