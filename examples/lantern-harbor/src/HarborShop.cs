using UnityEngine;

// A tiny made-up shop screen. It has the two mistakes `extract` looks for.
public class HarborShop : MonoBehaviour
{
    public void Show(Item item, int cost, int ships, int night)
    {
        Set("buy", L.T("shop.buy"));
        Set("price", L.F("shop.price", cost));
        Set("ships", L.Plural("hud.ships", ships));
        Set("night", L.F("hud.night", night));
        Set("name", L.T("item." + item.Id + ".name"));      // key built at run time
        if (item.Stock == 0) Set("note", L.T("shop.empty"));
        else Set("note", "Only a few left!");                // hard-coded text
        Set("footer", L.T("legal.refund"));
        Debug.Log("Shop opened for item " + item.Id);
    }

    public void Refunded(int cost) => Toast(L.F("shop.refund_done", cost));
    void Set(string slot, string text) { }
    void Toast(string text) { }
}
