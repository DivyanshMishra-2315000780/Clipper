export const films = Array.from({ length: 6 }, (_, i) => ({
  video: new URL(`./media/orbit${i}.mp4`, import.meta.url).href,
  poster: new URL(`./media/orbit${i}.jpg`, import.meta.url).href,
  title: [
    'Last light',
    'Midnight run',
    'A second moon',
    'On the record',
    'Inside the chip',
    'Reading the curve',
  ][i],
  category: ['Entertainment', 'Gaming', 'Education', 'Podcast', 'Technology', 'Business'][i],
}));
