import { useEffect, useRef, useState } from 'react';
import { Columns2, Pause, Play, Volume2, VolumeX, X } from 'lucide-react';
import { clock } from './model';

export default function VersionReview({
  url,
  versions,
  suspend,
}: {
  url: string;
  versions: number[];
  suspend: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [pair, setPair] = useState<number[]>([]);
  if (versions.length < 2) return null;
  return (
    <>
      <button
        onClick={() => {
          suspend();
          setPair(versions.slice(0, 2));
          dialog.current?.showModal();
        }}
      >
        <Columns2 /> Compare versions
      </button>
      <dialog ref={dialog} className="as-review" aria-label="Compare versions" onClose={() => setPair([])}>
        <div className="as-compare-title">
          <strong>Compare versions</strong>
          <button aria-label="Close comparison" onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </div>
        {pair.length === 2 && (
          <Players key={url + pair.join('-')} url={url} versions={versions} pair={pair} change={setPair} />
        )}
      </dialog>
    </>
  );
}

function Players({
  url,
  versions,
  pair,
  change,
}: {
  url: string;
  versions: number[];
  pair: number[];
  change: (pair: number[]) => void;
}) {
  const players = useRef<HTMLVideoElement[]>([]);
  const [duration, setDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [at, setAt] = useState(0);
  const [audio, setAudio] = useState(0);
  const [error, setError] = useState('');
  function pause() {
    players.current.forEach((v) => v.pause());
    setPlaying(false);
  }
  function seek(time: number) {
    pause();
    players.current.forEach((v) => (v.currentTime = time / 1000));
    setAt(time);
  }
  function metadata() {
    if (players.current.some((v) => v.error)) return;
    const lengths = players.current.map((v) => v.duration);
    if (lengths.length === 2 && lengths.every(Number.isFinite))
      setDuration(Math.floor(Math.min(...lengths) * 1000));
  }
  function unavailable() {
    pause();
    setDuration(0);
    setError('Render unavailable. Check the source files or choose another version.');
  }
  async function play() {
    if (at >= duration - 1) seek(0);
    setError('');
    try {
      await Promise.all(players.current.map((v) => v.play()));
      setPlaying(true);
    } catch {
      pause();
      setError('Playback interrupted. Try playing both versions again.');
    }
  }
  useEffect(() => {
    const videos = players.current;
    return () => videos.forEach((v) => v.pause());
  }, []);
  useEffect(() => {
    if (!playing) return;
    const [a, b] = players.current;
    let id: number;
    const sync = () => {
      const t = Math.round(a.currentTime * 1000);
      if (t >= duration || a.ended || b.ended) {
        pause();
        setAt(duration);
        return;
      }
      setAt(t);
      if (!b.seeking && Math.abs(a.currentTime - b.currentTime) > 0.08) b.currentTime = a.currentTime;
      id = requestAnimationFrame(sync);
    };
    id = requestAnimationFrame(sync);
    return () => cancelAnimationFrame(id);
  }, [playing, duration]);
  return (
    <>
      <div className="as-versions">
        {pair.map((revision, i) => {
          const name = i === 0 ? 'A' : 'B';
          return (
            <section key={i}>
              <label>
                {name}
                <select
                  aria-label={'Version ' + name}
                  value={revision}
                  onChange={(e) => change(pair.map((v, j) => (i === j ? Number(e.target.value) : v)))}
                >
                  {versions.map((n) => (
                    <option value={n} disabled={n === pair[1 - i]} key={n}>
                      Revision {n}
                    </option>
                  ))}
                </select>
              </label>
              <video
                ref={(el) => {
                  if (el) players.current[i] = el;
                }}
                aria-label={'Render ' + name}
                src={url + '/' + revision + '/film'}
                muted={audio !== i}
                preload="auto"
                playsInline
                onLoadedMetadata={metadata}
                onError={unavailable}
                onEnded={() => {
                  pause();
                  setAt(duration);
                }}
              />
              <button aria-pressed={audio === i} onClick={() => setAudio(i)}>
                {audio === i ? <Volume2 /> : <VolumeX />} Audio {name}
              </button>
            </section>
          );
        })}
      </div>
      <div className="as-tools">
        <button disabled={!duration} onClick={playing ? pause : play}>
          {playing ? (
            <>
              <Pause /> Pause both
            </>
          ) : (
            <>
              <Play /> Play both
            </>
          )}
        </button>
        <output>
          {clock(at)} / {clock(duration)}
        </output>
      </div>
      <input
        aria-label="Compare playhead"
        type="range"
        disabled={!duration}
        min={0}
        max={duration}
        value={at}
        onChange={(e) => seek(Number(e.target.value))}
      />
      <small role="status">
        {error || (duration ? 'Playback ends with the shorter cut.' : 'Loading both versions…')}
      </small>
    </>
  );
}
