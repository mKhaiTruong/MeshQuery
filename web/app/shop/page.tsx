import { RoleGate } from "@/components/orbit/gate";
import { ShopScreen } from "@/components/shop/ShopScreen";

export const metadata = { title: "Shop" };

/** Trang tiền rò: chủ shop thả 2 file, không qua Analyst. Backend phải bật cờ `shop_page` (SHOP_PAGE=1). */
export default function ShopRoute() {
  return (
    <RoleGate role="manager" demoId="mgr_01">
      <ShopScreen />
    </RoleGate>
  );
}
