/**
 * Module rỗng thay cho `fs` / `path` / `crypto` ở bundle trình duyệt (xem next.config.ts): file emscripten của
 * @diffusionstudio/vits-web chỉ require chúng trong nhánh Node, trình duyệt không bao giờ chạy tới.
 */
export {};
