/** Đọc 1 số vặn được (khối biến đầu .root, desk.module.css) cho animation phải chạy bằng JS vì cần đo chỗ xuất phát.
 *  Số chỉ nằm ở CSS: design/labs/desk-lab.html nạp cùng file đó. Bỏ đơn vị: ms, deg và tỉ lệ đều dùng thẳng được. */
export const knob = (el: Element, name: `--${string}`) => parseFloat(getComputedStyle(el).getPropertyValue(name));
