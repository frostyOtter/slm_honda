import { redirect } from "next/navigation";

// Customer + Internal giờ nằm chung trang gốc `/` (xem components/CustomerConsole).
// Giữ route cũ khỏi chết bằng cách redirect về `/`.
export default function CustomerPage() {
  redirect("/");
}
