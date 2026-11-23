import type { Metadata } from "next";
import "./globals.css";
import { BuilderProvider } from "@/components/BuilderContext";
import { Shell } from "@/components/Shell";

export const metadata: Metadata = {
  title: "VOBE | Proof-of-Work Builder Matchmaker",
  description:
    "Semantic co-founder and hackathon teammate matching grounded in real GitHub commit history and shipped repositories.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="font-sans antialiased">
        <BuilderProvider>
          <Shell>{children}</Shell>
        </BuilderProvider>
      </body>
    </html>
  );
}
