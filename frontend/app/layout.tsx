import type { Metadata } from "next";
import "./studio.css";

export const metadata: Metadata = {
  title: "Room AI Studio",
  description: "Plan a room makeover with a bilingual AI designer.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
