// Expert sans trading : exporte le calendrier économique de MT5 pour le robot Nkap.
// Installation : copier dans MQL5\Experts, compiler (F7) dans MetaEditor, puis glisser
// « CalendrierNkap » sur n'importe quel graphique. Il n'envoie aucun ordre.
// Fichier produit : dossier commun MT5 \Files\Nkap\calendrier.csv (heures en UTC).

input int JoursAvant = 7;                 // jours d'annonces à venir exportés
input int MinutesRafraichissement = 5;    // fréquence d'export

int OnInit()
{
   FolderCreate("Nkap", FILE_COMMON);
   EventSetTimer(MathMax(1, MinutesRafraichissement) * 60);
   Exporter();
   return INIT_SUCCEEDED;
}

void OnDeinit(const int raison)
{
   EventKillTimer();
}

void OnTimer()
{
   Exporter();
}

void OnTick()
{
}

void Exporter()
{
   datetime serveur = TimeTradeServer();
   if(serveur == 0)
      return;
   // Le calendrier MQL5 est exprimé en heure du serveur de trading : conversion en UTC.
   long decalage = (long)(serveur - TimeGMT());
   MqlCalendarValue valeurs[];
   if(CalendarValueHistory(valeurs, serveur - 86400, serveur + JoursAvant * 86400) < 0)
   {
      Print("CalendrierNkap : calendrier indisponible, erreur ", GetLastError());
      return;
   }
   int fichier = FileOpen("Nkap\\calendrier.tmp", FILE_WRITE | FILE_CSV | FILE_ANSI | FILE_COMMON, ';');
   if(fichier == INVALID_HANDLE)
   {
      Print("CalendrierNkap : écriture impossible, erreur ", GetLastError());
      return;
   }
   FileWrite(fichier, "utc", "devise", "importance", "evenement");
   int lignes = 0;
   for(int i = 0; i < ArraySize(valeurs); i++)
   {
      MqlCalendarEvent evenement;
      MqlCalendarCountry pays;
      if(!CalendarEventById(valeurs[i].event_id, evenement) || !CalendarCountryById(evenement.country_id, pays))
         continue;
      if(evenement.importance < CALENDAR_IMPORTANCE_MODERATE)
         continue;
      string nom = evenement.name;
      StringReplace(nom, ";", ",");
      FileWrite(fichier, (long)valeurs[i].time - decalage, pays.currency, (int)evenement.importance, nom);
      lignes++;
   }
   FileClose(fichier);
   if(!FileMove("Nkap\\calendrier.tmp", FILE_COMMON, "Nkap\\calendrier.csv", FILE_COMMON | FILE_REWRITE))
      Print("CalendrierNkap : remplacement impossible, erreur ", GetLastError());
   else
      Comment(StringFormat("CalendrierNkap : %d annonces exportées à %s", lignes,
                           TimeToString(TimeLocal(), TIME_MINUTES)));
}
