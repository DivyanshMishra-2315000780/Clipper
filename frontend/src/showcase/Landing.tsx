import { useState, useEffect, useRef } from 'react';
import {
  ArrowUpRight,
  ArrowRight,
  Menu,
  X,
  Play,
  Maximize,
  Check,
  Copy,
  Moon,
  Sun,
  Pause,
} from 'lucide-react';
import { Brand } from '../components/Brand';
import { films } from './media';
import { Player, useVisible } from './Player';
import './landing.css';
import './sequence.css';

const steps = [
  ['Discover', 'Save promising topics. Check where each source came from.'],
  ['Import', 'Bring in footage you own or have permission to edit.'],
  ['Analyze', 'Review transcription, scenes and the story of the full recording.'],
  ['Choose', 'Inspect why a moment was selected and where it starts.'],
  ['Frame', 'Review shot choices and the vertical composition.'],
  ['Caption', 'Adjust subtitle cues, titles and style before rendering.'],
  ['Route', 'Check the schedule, license and approval for each destination. Live transfers are disabled.'],
  ['Learn', 'Compare recorded results. Missing metrics stay unavailable.'],
];
function Story({ quiet }: { quiet: boolean }) {
  const [step, pick] = useState(0);
  const area = useRef<HTMLDivElement>(null);
  const visible = useVisible(area);
  useEffect(() => {
    if (quiet || !visible || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const scroll = () => {
      const box = area.current!.getBoundingClientRect();
      pick(
        Math.min(
          7,
          Math.max(0, Math.floor((8 * (innerHeight * 0.72 - box.top)) / (box.height + innerHeight * 0.3))),
        ),
      );
    };
    window.addEventListener('scroll', scroll, { passive: true });
    return () => window.removeEventListener('scroll', scroll);
  }, [visible, quiet]);
  return (
    <section id="features" className="chapter">
      <small>01 / Workflow</small>
      <h2>
        From the first frame
        <br />
        to the final cut.
      </h2>
      <div className="story" ref={area}>
        <div>
          {steps.map(([label], i) => (
            <button key={i} onClick={() => pick(i)} aria-pressed={i === step}>
              <samp>0{i + 1}</samp>
              {label}
              <ArrowRight />
            </button>
          ))}
        </div>
        <article>
          <div className={'story-still step' + step}>
            <img key={step} loading="lazy" src={films[[1, 0, 2, 1, 0, 2, 1, 5][step]].poster} alt="" />
            {step === 2 && <div className="reticle" />}
            {step === 5 && <strong>Beyond the horizon</strong>}
          </div>
          <h3>{steps[step][0]}</h3>
          <p>{steps[step][1]}</p>
        </article>
      </div>
    </section>
  );
}
function Gallery({ quiet }: { quiet: boolean }) {
  const [filter, set] = useState('All'),
    [current, open] = useState(-1),
    [hover, point] = useState(-1);
  const modal = useRef<HTMLDialogElement>(null),
    section = useRef<HTMLElement>(null);
  const visible = useVisible(section);
  return (
    <section id="solutions" className="chapter" ref={section}>
      <small>02 / Original motion studies</small>
      <h2>Find your format.</h2>
      <div className="filter">
        {['All', ...films.map((f) => f.category)].map((c) => (
          <button key={c} aria-pressed={filter === c} onClick={() => set(c)}>
            {c}
          </button>
        ))}
      </div>
      <div className="gallery">
        {films.map((f, i) =>
          filter === 'All' || filter === f.category ? (
            <button
              key={f.title}
              onMouseEnter={() => point(i)}
              onMouseLeave={() => point(-1)}
              onFocus={() => point(i)}
              onBlur={() => point(-1)}
              onClick={() => {
                open(i);
                point(-1);
                modal.current?.showModal();
              }}
            >
              <div>
                {hover === i && visible && !quiet && current < 0 ? (
                  <video autoPlay loop muted playsInline src={f.video} />
                ) : (
                  <img loading="lazy" alt="" src={f.poster} />
                )}
                <Maximize />
              </div>
              <span>{f.title}</span> <samp>{f.category}</samp>
            </button>
          ) : null,
        )}
      </div>
      <dialog ref={modal} aria-label="Film preview" onClose={() => open(-1)}>
        {current >= 0 && (
          <>
            <button autoFocus onClick={() => modal.current?.close()} aria-label="Close preview">
              <X />
            </button>
            <h3>{films[current].title}</h3>
            <p>Original animation · {films[current].note}</p>
            <video autoPlay={!quiet} controls playsInline muted src={films[current].video} />
          </>
        )}
      </dialog>
    </section>
  );
}

function Channels() {
  const [start, replay] = useState(0),
    [index, choose] = useState(0);
  const values = [12, 18, 15, 26, 22, 34, 31];
  return (
    <section className="chapter" id="publishing">
      <small>04 / Publishing simulation</small>
      <h2>
        Three channels.
        <br />
        Independent queues.
      </h2>
      <div className="story distribution">
        <div>
          <p>Run three sample deliveries together. No accounts are connected here.</p>
          <button className="pill" onClick={() => replay(start + 1)}>
            <Play size={17} /> Run simulation
          </button>
          <div key={start} className={start ? 'flow active' : 'flow'}>
            {films.slice(0, 3).map((f, i) => (
              <div key={i}>
                <img loading="lazy" src={f.poster} alt="" />
                <span>
                  {f.title} <samp>YouTube {['A', 'B', 'C'][i]}</samp>
                  <i />
                </span>
              </div>
            ))}
          </div>
        </div>
        <article>
          <small>Illustrative data / Views</small>
          <h3>
            Day {index + 1} · {values[index]} views
          </h3>
          <div className="plot">
            {values.map((v, i) => (
              <button
                aria-pressed={i === index}
                aria-label={'Day ' + (i + 1) + ', ' + v + ' example views'}
                onFocus={() => choose(i)}
                onClick={() => choose(i)}
                onMouseEnter={() => choose(i)}
                key={i}
                style={{ height: v * 2.55 + '%' }}
              />
            ))}
          </div>
          <p>Select a day to inspect the example.</p>
        </article>
      </div>
    </section>
  );
}
function Pricing() {
  const [year, bill] = useState(false),
    [hours, count] = useState('10'),
    [rate, price] = useState(''),
    [plan, select] = useState('Local');
  return (
    <section className="chapter" id="pricing">
      <small>05 / Plan your workload</small>
      <h2>Start in your studio.</h2>
      <div className="filter">
        {['Monthly', 'Annual'].map((v, i) => (
          <button key={v} aria-pressed={year === !!i} onClick={() => bill(!!i)}>
            {v}
          </button>
        ))}
      </div>
      <div className="plans">
        {[
          ['Local', 'Single-user editing and export', 'Your disk and CPU'],
          ['Workspace', 'Team roles and approval queues', 'Operator-defined quotas'],
          ['Enterprise', 'Deployment and retention review', 'To be agreed'],
        ].map(([name, info, limit]) => (
          <button key={name} onClick={() => select(name)} aria-pressed={plan === name}>
            <strong>
              {name}
              {plan === name && <Check />}
            </strong>
            <span>{info}</span>
            <span>{limit}</span>
          </button>
        ))}
      </div>
      <p>{plan} selected · Billing unavailable. Estimate processing using your own cost assumptions.</p>
      <div className="caption-edit">
        <label>
          Hours per month
          <input type="number" min={0} value={hours} onChange={(e) => count(e.target.value)} />
        </label>
        <label>
          Assumed cost per hour (USD)
          <input
            type="number"
            min={0}
            step=".01"
            placeholder="Enter rate"
            value={rate}
            onChange={(e) => price(e.target.value)}
          />
        </label>
        <output>
          {rate && hours && +rate >= 0 && +hours >= 0 && isFinite(+hours * +rate * 12)
            ? '$' + (+hours * +rate * (year ? 12 : 1)).toFixed(2) + (year ? ' / year' : ' / month')
            : 'Enter a valid workload and rate'}
        </output>
      </div>
    </section>
  );
}
export default function Landing() {
  const [menu, toggle] = useState(false),
    [quiet, silence] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [light, theme] = useState(false),
    [copy, done] = useState(false);
  const info = useRef<HTMLDialogElement>(null);
  const workspace = (import.meta as any).env.VITE_WORKSPACE_ORIGIN;
  const nav = ['Product', 'Features', 'Solutions', 'Pricing', 'Docs'];
  const [active, mark] = useState('Product');
  useEffect(() => {
    const io = new IntersectionObserver(
      (items) =>
        items.forEach((item) => {
          if (item.isIntersecting) mark(item.target.id);
        }),
      { rootMargin: '-14% 0px -58%' },
    );
    document.querySelectorAll('.site [id]').forEach((item) => io.observe(item));
    return () => io.disconnect();
  }, []);
  return (
    <main
      className={'site' + (quiet ? ' quiet' : '') + (light ? ' day' : '')}
      onKeyDown={(e) => {
        if (e.key === 'Escape') toggle(false);
      }}
    >
      <header className="floating">
        <a href="#product" aria-label="Clipper home">
          <Brand />
        </a>
        <nav className={menu ? 'show' : ''}>
          {nav.map((n) => (
            <a
              key={n}
              aria-current={active.toLowerCase() === n.toLowerCase() ? 'location' : undefined}
              href={'#' + n.toLowerCase()}
              onClick={() => toggle(false)}
            >
              {n}
            </a>
          ))}
        </nav>
        <button aria-label="Switch theme" className="theme" onClick={() => theme(!light)}>
          {light ? <Moon size={17} /> : <Sun size={17} />}
        </button>
        {workspace && /^https:\/\//.test(workspace) ? (
          <a href={workspace}>Sign in</a>
        ) : (
          <button className="signin" onClick={() => info.current?.showModal()}>
            Sign in
          </button>
        )}
        <a className="start" href="/studio">
          Get started <ArrowUpRight size={16} />
        </a>
        <button
          className="hamburger"
          aria-label="Toggle menu"
          aria-expanded={menu}
          onClick={() => toggle(!menu)}
        >
          {menu ? <X /> : <Menu />}
        </button>
      </header>
      <dialog ref={info}>
        <button aria-label="Close" onClick={() => info.current?.close()}>
          <X />
        </button>
        <h3>Workspace sign-in</h3>
        <p>
          This installation runs locally. Use your organization’s hosted workspace link to sign in. The local
          editor needs no credentials.
        </p>
        <a href="/studio" className="pill">
          Open local studio
        </a>
      </dialog>
      <section className="opening" id="product">
        <small>
          <i /> AI VIDEO EDITING STUDIO
        </small>
        <h1>
          One video. <em>Many cuts.</em>
        </h1>
        <p>
          Find the moments that matter. Turn long footage into captioned shorts and polished long-form edits.
        </p>
        <div className="hero-actions">
          <a href="/studio" className="pill">
            Open studio <ArrowUpRight size={18} />
          </a>
          <a href="#editor">
            <Play size={15} fill="currentColor" /> Try the editor
          </a>
        </div>
        <div className="hero-scroll">
          <Player quiet={quiet} />
        </div>
      </section>
      <Story quiet={quiet} />
      <Gallery quiet={quiet} />
      <section className="chapter" id="editor">
        <small>03 / Interactive demo</small>
        <h2>Make the cut yours.</h2>
        <p>
          Drag to compare the grade. Switch to vertical, track the aircraft and write a caption. This silent
          study stays in your browser.
        </p>
        <Player compare quiet={quiet} />
        <a href="/studio#shorts" className="text-link">
          Explore Shorts Studio <ArrowUpRight />
        </a>
      </section>
      <Channels />
      <Pricing />
      <section id="docs" className="chapter guide">
        <small>Studio guide</small>
        {[
          [
            'Getting started',
            'Open the local studio, select Upload Videos and choose a file you can edit. Review its analysis, then generate a short, adjust subtitle cues and check the rendered preview.',
          ],
          [
            'Privacy',
            'Public examples use original animation. The local editor uses the configured local library. Keep it on loopback. Hosted workspaces use their own access controls.',
          ],
          [
            'Terms and rights',
            'Only process material you are authorized to use. Check ownership, allowed platforms, derivative rights and attribution before scheduling. Commercial terms are unavailable.',
          ],
          [
            'Contact',
            'For workspace access or enterprise setup, share the following request with your workspace administrator.',
          ],
        ].map(([title, body]) => (
          <details key={title}>
            <summary>{title}</summary>
            <p>{body}</p>
            {title === 'Contact' && (
              <button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(
                      'Please review Clipper workspace access, usage and deployment requirements.',
                    );
                    done(true);
                  } catch {
                    window.prompt('Copy request', 'Please review Clipper workspace access and deployment.');
                  }
                }}
              >
                <Copy size={16} /> {copy ? 'Copied' : 'Copy setup request'}
              </button>
            )}
          </details>
        ))}
      </section>
      <footer>
        <Brand />
        <h2>Roll the first frame.</h2>
        <a className="pill" href="/studio">
          Open studio <ArrowRight size={18} />
        </a>
        <button aria-pressed={quiet} onClick={() => silence(!quiet)}>
          {quiet ? 'Enable motion' : 'Reduce motion'}
        </button>
      </footer>
    </main>
  );
}
