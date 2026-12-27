// The blurred dish slideshow behind the landing page, the profile form, the login page and the loading screen.
// One instance is shared by those routes, so the slideshow keeps going (no restart) when "Try now" opens the form.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";

// Add, remove or reorder dishes here. focus is the part of the photo to keep in view on narrow screens.
const DISHES = [
  { name: "Biryani", focus: "36%", src: "https://images.unsplash.com/photo-1642821373181-696a54913e93?w=1600&q=80&auto=format&fit=crop" },
  { name: "Butter chicken", focus: "58%", src: "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=1600&q=80&auto=format&fit=crop" },
  { name: "Masala dosa", focus: "52%", src: "https://images.unsplash.com/photo-1668236543090-82eba5ee5976?w=1600&q=80&auto=format&fit=crop" },
  { name: "Samosa", focus: "50%", src: "https://images.unsplash.com/photo-1601050690597-df0568f70950?w=1600&q=80&auto=format&fit=crop" },
  { name: "Tikka", focus: "44%", src: "https://images.unsplash.com/photo-1666001120694-3ebe8fd207be?w=1600&q=80&auto=format&fit=crop" },
  { name: "Thali", focus: "74%", src: "https://images.unsplash.com/photo-1589778655375-3e622a9fc91c?w=1600&q=80&auto=format&fit=crop" },
];
const HOLD = 5000; // ms each photo stays up

const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

type Slideshow = { dish: string; playing: boolean; toggle: () => void };
const SlideshowContext = createContext<Slideshow>({ dish: "", playing: false, toggle: () => {} });
export const useSlideshow = () => useContext(SlideshowContext);

/** Layout route. `show` is false on pages with their own background (the chat), which unmounts the slideshow. */
export default function DishBackdrop({ show }: { show: boolean }) {
  const [dish, setDish] = useState("");
  const [playing, setPlaying] = useState(() => !calm());
  return (
    <SlideshowContext.Provider value={{ dish, playing, toggle: () => setPlaying((p) => !p) }}>
      {show && <Slides playing={playing} onDish={setDish} />}
      <Outlet />
    </SlideshowContext.Provider>
  );
}

function Slides({ playing, onDish }: { playing: boolean; onDish: (name: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const playingRef = useRef(playing);
  const queueRef = useRef(() => {});

  useEffect(() => {
    playingRef.current = playing;
    queueRef.current();
  }, [playing]);

  useEffect(() => {
    const el = box.current!;
    const imgs: (HTMLImageElement | undefined)[] = [];
    const ready: (Promise<boolean> | undefined)[] = [];
    let at = -1, timer = 0, busy = false, alive = true;

    // The next two photos are fetched ahead of time; one that fails to load is skipped.
    const load = (i: number) =>
      (ready[i] ??= new Promise<boolean>((ok) => {
        const img = (imgs[i] = new Image());
        img.alt = "";
        img.decoding = "async";
        img.onload = () => ok(true);
        img.onerror = () => ok(false);
        img.style.objectPosition = `${DISHES[i].focus} 50%`;
        img.src = DISHES[i].src;
        el.append(img);
      }));

    const queue = () => {
      clearTimeout(timer);
      if (alive && playingRef.current && !document.hidden) timer = window.setTimeout(step, HOLD);
    };

    const step = async () => {
      if (busy || !alive) return;
      busy = true;
      for (let n = 1; n <= DISHES.length; n++) {
        const i = (at + n) % DISHES.length;
        if (!(await load(i))) continue;
        if (!alive) return;
        // The old photo stays solid underneath while the new one fades in on top.
        imgs.forEach((im) => im?.classList.remove("was"));
        if (at >= 0) imgs[at]?.classList.replace("on", "was");
        imgs[i]!.getBoundingClientRect();
        imgs[i]!.classList.add("on");
        onDish(DISHES[i].name);
        at = i;
        for (const k of [1, 2]) load((i + k) % DISHES.length);
        break;
      }
      busy = false;
      queue();
    };

    queueRef.current = queue;
    document.addEventListener("visibilitychange", queue);
    step();
    return () => {
      alive = false;
      clearTimeout(timer);
      queueRef.current = () => {};
      document.removeEventListener("visibilitychange", queue);
      el.replaceChildren();
    };
  }, [onDish]);

  return (
    <div className="dish-backdrop" aria-hidden="true">
      <div className="slides" ref={box} />
    </div>
  );
}
