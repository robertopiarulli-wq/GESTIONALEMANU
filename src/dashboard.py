"""Indicatori commerciali indipendenti dall'interfaccia."""
import pandas as pd

STATUS = {'nuovo':'Nuovi', 'da_visitare':'Da visitare', 'visitato':'Visitati', 'cliente':'Clienti', 'non_interessa':'Non interessati', 'cestino':'Cestino'}

def summarize(df, today=None):
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    counts = df['stato_visita'].value_counts()
    active = df[~df['stato_visita'].isin(['cestino','non_interessa'])]
    dates = pd.to_datetime(active['prossimo_appuntamento'], errors='coerce', format='mixed')
    return {'total':len(df), 'new':int(counts.get('nuovo',0)), 'prospects':int(counts.get('da_visitare',0)+counts.get('visitato',0)), 'clients':int(counts.get('cliente',0)), 'overdue':int((dates < today).sum()), 'upcoming':int(((dates >= today)&(dates < today+pd.Timedelta(days=7))).sum()), 'statuses':{**{label:int(counts.get(key,0)) for key,label in STATUS.items()}, 'Altro':int((~df['stato_visita'].isin(STATUS)).sum())}}
