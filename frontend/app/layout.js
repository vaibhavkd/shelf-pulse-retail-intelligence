import "./globals.css";

export const metadata = {
  title: "Shelf Pulse | Retail intelligence",
  description: "Shelf auditing and inventory intelligence for retail teams.",
};

export default function RootLayout({ children }) {
  return <html lang="en"><body>{children}</body></html>;
}
