import type { Metadata } from "next";
import { Inter, Outfit, Space_Grotesk, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import Navbar from "@/components/Navbar";
import BottomNav from "@/components/BottomNav";
import FloatingBackButton from "@/components/FloatingBackButton";
import SubheaderTabs from "@/components/SubheaderTabs";
import Breadcrumb from "@/components/Breadcrumb";
import { BreadcrumbProvider } from "@/components/BreadcrumbContext";
import Footer from "@/components/Footer";
import TelegramInit from "@/components/TelegramInit";
import { getPublicConfig, DEFAULT_SOCIAL_LINKS, PublicConfig } from "@/lib/api";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import TopRouteLoader from "@/components/TopRouteLoader";
import WinterAtmosphere from "@/components/WinterAtmosphere";
import YearReviewGate from "@/components/year-review/YearReviewGate";
import Script from "next/script";

const inter = Inter({ subsets: ["latin", "cyrillic"], variable: '--font-inter' });
const outfit = Outfit({ subsets: ["latin"], variable: '--font-outfit' });
const spaceGrotesk = Space_Grotesk({ subsets: ["latin"], variable: '--font-space-grotesk' });
const jetbrainsMono = JetBrains_Mono({ subsets: ["latin"], variable: '--font-jetbrains-mono' });

export const metadata: Metadata = {
  title: "MediaPlus - Eng so'nggi kinolar va seriallar",
  description: "Telegram tarmog'idagi eng katta va qulay kino bazasi",
  openGraph: {
    title: "MediaPlus - Eng so'nggi kinolar va seriallar",
    description: "MediaPlus orqali eng sara kinolarni bepul tomosha qiling. Eng katta kino katalogi.",
    url: "https://kinochi-project-alpha.vercel.app",
    siteName: "MediaPlus",
    images: [
      {
        url: "https://kinochi-project-alpha.vercel.app/default-og-image.jpg", 
        width: 1200,
        height: 630,
        alt: "MediaPlus - Bosh sahifa",
      },
    ],
    locale: "uz_UZ",
    type: "website",
  },
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  let publicConfig: PublicConfig = {
    bot_username: process.env.NEXT_PUBLIC_BOT_USERNAME || "MediaPlusOfficialBot",
    website_url: "https://kinochi-project-alpha.vercel.app",
    stream_enabled: false,
    social_links: DEFAULT_SOCIAL_LINKS,
  };
  try {
    publicConfig = await getPublicConfig();
  } catch (e) {
    console.error("Failed to fetch public config for layout:", e);
  }

  return (
    <html lang="uz" className="dark" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `(function(){try{var d=document.documentElement,n=navigator,c=n.connection||n.mozConnection||n.webkitConnection,m=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;if((c&&c.saveData)||(typeof n.deviceMemory==='number'&&n.deviceMemory<=2)||(typeof n.hardwareConcurrency==='number'&&n.hardwareConcurrency<=2)||m){d.classList.add('low-end-device');}var t=localStorage.getItem('kinochi_theme');var prefersDark=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;var isLight=(t==='light')||(t!=='dark'&&!prefersDark);if(isLight){d.classList.remove('dark');d.classList.add('light');}else{d.classList.add('dark');d.classList.remove('light');}}catch(e){}})();`,
          }}
        />
        <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet" />
      </head>
      <body className={`${inter.variable} ${outfit.variable} ${spaceGrotesk.variable} ${jetbrainsMono.variable} pure-minimal bg-background-obsidian text-text-primary font-body-md text-body-md antialiased overflow-x-clip`} suppressHydrationWarning>
        <Script src="https://telegram.org/js/telegram-web-app.js" strategy="afterInteractive" />
        <script
          dangerouslySetInnerHTML={{
            __html: `(function(){try{if(document.documentElement.classList.contains('light')){document.body.classList.add('light-theme');}}catch(e){}})();`,
          }}
        />
        <AuthProvider initialBotUsername={publicConfig.bot_username} initialStreamEnabled={publicConfig.stream_enabled}>
          <BreadcrumbProvider>
            <WinterAtmosphere />
            <YearReviewGate />
            <TopRouteLoader />
            <TelegramInit />
            <Navbar pages={[]} socialLinks={publicConfig.social_links} />

            <main className="min-h-screen pb-20 xl:pb-0">
              <SubheaderTabs />
              <Breadcrumb />
              {children}
            </main>
            
            <BottomNav />
            <FloatingBackButton />
            <Footer botUsername={publicConfig.bot_username} socialLinks={publicConfig.social_links} />
          </BreadcrumbProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
