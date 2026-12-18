public class TitleScreen
{
    static readonly string[] Buttons = { L.T("menu.start"), L.T("menu.continue"), L.T("menu.settings"), L.T("menu.wiki") };
    static readonly string[] Orla = { L.T("story.orla.hello"), L.T("story.orla.storm") };
    string Greet(string player) => L.F("story.orla.name", player);
}
