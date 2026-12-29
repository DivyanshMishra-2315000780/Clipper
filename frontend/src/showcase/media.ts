const studies = [
  [0, 'Last light', 'Travel', 'Track the aircraft while moving from landscape to portrait.'],
  [1, 'Midnight run', 'Gaming', 'Keep the moving player inside the action frame.'],
  [11, 'Below the surface', 'Documentary', 'Reveal a chapter label after the establishing shot.'],
  [6, 'On the record', 'Podcast', 'Follow two speakers and alternate the question and answer.'],
  [7, 'Orbit in motion', 'Education', 'Keep the diagram and its explanatory heading legible together.'],
  [8, 'In focus', 'Product', 'Pin the lens specification beside the product.'],
  [9, 'Phase shift', 'Motion', 'Follow the frame counter through a seamless loop.'],
  [10, 'The next chapter', 'Business', 'Keep speaker labels separate from interview captions.'],
] as const;
export const films = studies.map(([i, title, category, note]) => ({
  video: new URL(`./media/orbit${i}.mp4`, import.meta.url).href,
  poster: new URL(`./media/orbit${i}.jpg`, import.meta.url).href,
  title,
  category,
  note,
}));
