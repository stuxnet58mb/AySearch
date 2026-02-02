import { useEffect, useMemo, useState } from "react";
import "./index.css";

type Article = {
  article_id: string;
  title: string;
  price?: string | null;
  source?: string | null;
  telegram_url?: string | null;
};

type LinkItem = {
  label: string;
  url: string;
  track_url: string;
};

type MoreItem = {
  article_id: string;
  title: string;
  price?: string | null;
  created_at?: string | null;
};

type ApiPayload = {
  article: Article;
  links: LinkItem[];
  views: number;
  clicks: number;
};

function getArticleId(): string | null {
  const parts = window.location.pathname.split("/").filter(Boolean);
  // expect /{id}/choose
  if (parts.length >= 2 && parts[1] === "choose") {
    return parts[0];
  }
  return null;
}

export default function App() {
  const articleId = useMemo(() => getArticleId(), []);
  const [data, setData] = useState<ApiPayload | null>(null);
  const [more, setMore] = useState<MoreItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!articleId) return;
    (async () => {
      setLoading(true);
      const res = await fetch(`/api/articles/${articleId}`);
      const json = await res.json();
      if (!res.ok) {
        setLoading(false);
        return;
      }
      setData(json);
      const moreRes = await fetch(`/api/articles/${articleId}/more`);
      if (moreRes.ok) {
        const moreJson = await moreRes.json();
        setMore(moreJson.items || []);
      }
      setLoading(false);
    })();
  }, [articleId]);

  if (!articleId) {
    return (
      <div className="page">
        <div className="container">
          <div className="card">
            <h1 className="logo">
              <span className="logo-ay">Ay</span>Search
            </h1>
            <p>URL invalide. Utilise /{`{id}`}/choose</p>
          </div>
        </div>
      </div>
    );
  }

  if (loading || !data) {
    return (
      <div className="page">
        <div className="container">
          <div className="card">Chargement…</div>
        </div>
      </div>
    );
  }

  const { article, links, views, clicks } = data;

  return (
    <div className="page">
      <div className="container">
        <header className="header">
          <div className="logo">
            <span className="logo-ay">Ay</span>Search
          </div>
          <div className="stats">
            <span>Views: {views}</span>
            <span>Clicks: {clicks}</span>
          </div>
        </header>

        <div className="hero">
          <div>
            <div className="pill">📦: {article.title}</div>
            <div className="pill">💵: {article.price ?? "N/A"}</div>
            <div className="pill">🌐: {article.source ?? "unknown"}</div>
            {article.telegram_url && (
              <a className="tg" href={article.telegram_url} target="_blank" rel="noreferrer">
                Telegram Source
              </a>
            )}
          </div>
          <div className="hero-right">
            <div className="badge">Choisis ton fournisseur</div>
            <p>Liens trackés, rapide et clean.</p>
          </div>
        </div>

        <div className="grid">
          {links.map((link) => (
            <a className="card link-card" key={link.track_url} href={link.track_url} target="_blank" rel="noreferrer">
              <div className="link-title">{link.label}</div>
              <div className="link-url">{link.url}</div>
              <div className="link-cta">Ouvrir</div>
            </a>
          ))}
        </div>

        {more.length > 0 && (
          <section className="more">
            <h2>Plus du même canal</h2>
            <div className="grid">
              {more.map((m) => (
                <a className="card" key={m.article_id} href={`/${m.article_id}/choose`}>
                  <div className="link-title">{m.title}</div>
                  <div className="link-url">💵: {m.price ?? "N/A"}</div>
                </a>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}