// Nomes das 12 áreas da Avaliação dos Valores, para listas e etiquetas. São só os nomes: o texto que a pessoa escreveu
// vem sempre da Violet (`goals.valueAreas`) e nunca fica guardado no aparelho.

export const VALUE_LABEL: Record<string, string> = {
  familia: 'Relações familiares', intimidade: 'Casamento / relações íntimas', parentalidade: 'Parentalidade', amizades: 'Amizades / vida social',
  carreira: 'Carreira / emprego', educacao: 'Educação / desenvolvimento pessoal', lazer: 'Recreação / diversão', espiritualidade: 'Espiritualidade',
  comunidade: 'Vida em comunidade', saude: 'Autocuidado físico / saúde', ambiente: 'Ambiente / sustentabilidade', arte: 'Arte / estética',
}

/** Área de saúde: o conteúdo dela nunca sai da Makima. */
export const HEALTH_AREA = 'saude'
