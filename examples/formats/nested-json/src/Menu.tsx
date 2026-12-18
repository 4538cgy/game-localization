export function Menu({ t, crew, tip }) {
  return (
    <nav>
      <button>{t("menu.start")}</button>
      <button>{t("menu.quit")}</button>
      <p>{t("crew.count", { n: crew })}</p>
      <small>{t(`tips[${tip}]`)}</small>
      <p>Made by two people</p>
    </nav>
  );
}
