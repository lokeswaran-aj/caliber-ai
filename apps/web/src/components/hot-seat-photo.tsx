import tall from "@/assets/hot-seat-tall.jpg";
import wide from "@/assets/hot-seat-wide.jpg";
import { getImageProps } from "next/image";

/** For photo panels inside the signed-in page measure. */
export const PHOTO_PANEL_SIZES = "(min-width: 1152px) 1104px, 100vw";

/**
 * The empty red chair on a sky sweep. Decorative wherever it appears: the
 * surrounding heading carries the meaning, so the alt text stays empty.
 *
 * One <picture> per spot, so a browser only downloads the crop it shows.
 */
function HotSeatPicture({
  wideMedia,
  wideSizes,
  tallSizes,
  className,
  eager,
}: {
  /** Media query for the wide crop. The tall crop is used everywhere else. */
  wideMedia: string;
  wideSizes: string;
  tallSizes: string;
  className: string;
  eager: boolean;
}) {
  const {
    props: { srcSet: wideSet },
  } = getImageProps({ alt: "", src: wide, sizes: wideSizes });
  const { props } = getImageProps({
    alt: "",
    src: tall,
    sizes: tallSizes,
    loading: eager ? "eager" : "lazy",
    fetchPriority: eager ? "high" : "auto",
  });

  return (
    <picture>
      <source media={wideMedia} srcSet={wideSet} sizes={wideSizes} />
      <img
        {...props}
        alt=""
        className={`absolute inset-0 size-full object-cover ${className}`}
      />
    </picture>
  );
}

/** Full-width panel: tall crop on phones, wide crop from tablets up. */
export function HotSeatHeroPhoto({
  eager = true,
  sizes = "100vw",
}: {
  eager?: boolean;
  sizes?: string;
}) {
  return (
    <HotSeatPicture
      eager={eager}
      wideMedia="(min-width: 768px)"
      wideSizes={sizes}
      // The tall crop covers by height on phones, so it renders wider than them.
      tallSizes="150vw"
      className="object-[18%_100%] md:object-[72%_60%]"
    />
  );
}

/** Auth pages: a shallow band on small screens, a half-page column on large. */
export function HotSeatSidePhoto() {
  return (
    <HotSeatPicture
      eager
      wideMedia="(max-width: 1023px)"
      wideSizes="100vw"
      tallSizes="50vw"
      className="object-[50%_38%] lg:object-bottom"
    />
  );
}
