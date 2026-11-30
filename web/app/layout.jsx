import "./style.css";

export const metadata = {
  title: "Get Me a Job | Resume to Application",
  description: "Match your resume to early-career jobs, check apply links and review tailored applications.",
};

export default function RootLayout({ children }) {
  return <html lang="en"><body>{children}</body></html>;
}
