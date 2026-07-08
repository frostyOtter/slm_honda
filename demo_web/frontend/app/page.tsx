import CustomerConsole from "@/components/CustomerConsole";
import InternalConsole from "@/components/InternalConsole";

// Gộp Customer + Internal vào một màn hình (thay 2 tab riêng): khách chat bên trái,
// hàng đợi ticket nội bộ bên phải — thấy luồng "tạo ticket → hiện bên nội bộ" cùng lúc.
export default function Home() {
  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">
      <section aria-label="Customer">
        <CustomerConsole />
      </section>
      <section aria-label="Internal">
        <InternalConsole />
      </section>
    </div>
  );
}
