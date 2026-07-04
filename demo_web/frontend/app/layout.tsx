import type { Metadata } from "next";
import "./globals.css";
import TopBar from "@/components/TopBar";

export const metadata: Metadata = {
  title: "Honda Entitlement Resolver",
  description: "AI Support Console",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <div className="mx-auto max-w-[1180px] px-5 pb-16 pt-6">
          <TopBar />
          <main>{children}</main>
        </div>
      </body>
    </html>
  );
}
