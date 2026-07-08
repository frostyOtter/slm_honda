import { redirect } from "next/navigation";

// Customer + Internal giờ nằm chung trang gốc `/` (xem components/InternalConsole).
// Giữ route cũ khỏi chết bằng cách redirect về `/`.
export default function ServicesPage() {
  redirect("/");
}
