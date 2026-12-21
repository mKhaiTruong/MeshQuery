import { ManagerOrbit } from "@/components/orbit/ManagerOrbit";

export const metadata = { title: "Hỏi · MeshQuery Manager (prototype)" };

/** Prototype UI Manager v2: đồng hồ quỹ đạo (trái) + chat tối giản (phải). Không đụng /ask, /tickets. Dữ liệu qua api (mock mặc định). */
export default function ManagerPage() {
  return <ManagerOrbit />;
}
