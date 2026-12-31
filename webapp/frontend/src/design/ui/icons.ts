// Vocabulário ÚNICO de ícones do app (Lucide). O mesmo conceito tem o mesmo ícone em qualquer página.
// Ícone novo: adicione aqui (nome semântico → componente Lucide). Emoji NUNCA é ícone de UI:
// só vale como conteúdo escolhido pelo usuário (ex.: o ícone de uma lista).

import {
  Activity, AlertTriangle, CloudOff, Apple, ArrowLeft, ArrowLeftRight, ArrowRight, AtSign, Award, Banknote, Bell, BookOpen, Brain, Calendar, CalendarDays, CalendarSync, Car, ChevronDown,
  ChevronLeft, ChevronRight, ChevronUp, Check, CheckCircle2, CircleQuestionMark, Clapperboard, Clock, Command, Copy, CreditCard, Download, Dumbbell, Ellipsis, Eye, EyeOff,
  FlaskConical, Film, Filter, Flag, Flame, Footprints, Gamepad2, Gift, GraduationCap, Grid2x2, HandCoins, Hash, Heart, HeartPulse, House, Inbox, Info, Keyboard, Landmark, Laptop, Layers, LayoutGrid,
  SquarePen, Leaf, Library, Link, List, ListChecks, Mail, MapPin, Medal, Menu, MessageSquare, Minus, Monitor, Moon, Palette, PawPrint, Pencil, PiggyBank, Pill, Plane, Play, Plus,
  Receipt, RefreshCw, Repeat, Route, Search, Shirt, ShoppingCart, SlidersHorizontal, Smartphone, Sparkles, Star, Sun, Sunrise, Tag, Target, Timer, Trash2, TrendingDown,
  TrendingUp, Trophy, Tv, Undo2, Upload, User, Users, Utensils, Wallet, X, Zap, BarChart3, ArrowUpDown,
  Bookmark, Camera, Droplets, Scale, Globe, Popcorn, RotateCcw, Sofa, Ticket,
  AlignLeft, BookCheck, BookX, Feather, FileText, Highlighter, LibraryBig, Pause, Store,
  Ban, Building2, MonitorPlay, RadioTower,
  Archive, ArchiveRestore, BedDouble, Bold, Briefcase, CalendarClock, ClipboardCheck, Code, Coffee, Columns3, Files, Folder, FolderOpen, GitBranch,
  GripVertical, Heading2, Hourglass, Italic, Lightbulb, ListOrdered, ListTodo, ListTree, Lock, LockOpen, Notebook, PanelRight, Pin, Quote, Sunset,
  Table, TreePine, AlarmClock, Maximize2, Minimize2, Mic, History, CloudMoon, Compass, Dices, Gem, Stamp, Type, Cake, GitMerge, Video, SendHorizontal, Network, GalleryVerticalEnd, Volume2, VolumeX, PenLine, FileInput, type LucideIcon,
  ChevronsDownUp, FilePlus2, NotebookPen, PanelLeft, PanelLeftClose, PanelRightClose, CornerDownRight, ArrowUpRight, Tags, Image as ImageIcon, Share2, ScanBarcode, ScanText,
} from 'lucide-react'

export const ICONS = {
  // ações
  cards: GalleryVerticalEnd, volume: Volume2, 'volume-off': VolumeX, pen: PenLine, import: FileInput, sliders: SlidersHorizontal,
  add: Plus, close: X, check: Check, edit: Pencil, register: SquarePen, delete: Trash2, undo: Undo2, copy: Copy, refresh: RefreshCw, download: Download, upload: Upload,
  search: Search, filter: Filter, sort: ArrowUpDown, group: Layers, more: Ellipsis, play: Play, link: Link, eye: Eye, 'eye-off': EyeOff, send: SendHorizontal, mic: Mic,
  // navegação
  home: House, back: ArrowLeft, forward: ArrowRight, left: ChevronLeft, right: ChevronRight, up: ChevronUp, down: ChevronDown, menu: Menu,
  apps: LayoutGrid, grid: Grid2x2, list: List, command: Command, keyboard: Keyboard,
  // sistema
  sun: Sun, moon: Moon, prefs: SlidersHorizontal, palette: Palette, phone: Smartphone, desktop: Monitor, bell: Bell, info: Info, help: CircleQuestionMark,
  warning: AlertTriangle, cloudOff: CloudOff, success: CheckCircle2, sparkles: Sparkles, minus: Minus,
  // tempo
  calendar: Calendar, days: CalendarDays, clock: Clock, timer: Timer, sunrise: Sunrise,
  // dados
  graph: Network, stats: BarChart3, 'trend-up': TrendingUp, 'trend-down': TrendingDown, trophy: Trophy, medal: Medal, award: Award, activity: Activity,
  // conceitos do domínio (um ícone por conceito, em todo o app)
  task: ListChecks, habit: Repeat, goal: Target, experiment: FlaskConical, focus: Timer, inbox: Inbox,
  book: BookOpen, movie: Film, anime: Clapperboard, series: Tv, person: User, people: Users, trip: Plane, money: Wallet, bank: Banknote,
  journal: MessageSquare, knowledge: Brain, library: Library, mail: Mail, tag: Tag, place: MapPin, mention: AtSign, hash: Hash, flag: Flag,
  // finanças (Nami, spec 071)
  card: CreditCard, invoice: Receipt, transfer: ArrowLeftRight, recurring: CalendarSync, income: TrendingUp, expense: TrendingDown,
  savings: PiggyBank, cart: ShoppingCart, loan: HandCoins, institution: Landmark,
  // cinema (Akane, spec 072): `movie` (Film) já existe acima; revisto não pode ser `habit` (Repeat)
  rewatch: RotateCcw, cinema: Ticket, couch: Sofa, watchlist: Bookmark, popcorn: Popcorn, globe: Globe,
  // livros (Frieren, spec 073): `book`, `library` e `watchlist` (Quero ler = "para depois") já existem acima
  shelf: LibraryBig, review: Feather, highlight: Highlighter, page: FileText, pause: Pause,
  abandon: BookX, finished: BookCheck, store: Store,
  // animes (Marin, spec 074): `anime`, `watchlist`, `rewatch`, `pause`, `heart` e `star` já existem acima; concluir = `check`
  episode: MonitorPlay, studio: Building2, airing: RadioTower, drop: Ban,
  // tarefas (Kaguya, spec 075): `task`, `habit`, `goal`, `experiment`, `focus`, `inbox`, `tag`, `flag`, `recurring`,
  // `calendar` e `grid` (Eisenhower) já existem acima. Um ícone por conceito.
  kanban: Columns3, folder: Folder, 'folder-open': FolderOpen, 'weekly-review': ClipboardCheck, forest: TreePine,
  archive: Archive, restore: ArchiveRestore, work: Briefcase, personal: House, blocked: Lock, unblocked: LockOpen,
  waiting: Hourglass, defer: CalendarClock, 'follow-up': AlarmClock, dependency: GitBranch, template: Files, history: History,
  subtasks: ListTree, drag: GripVertical, checklist: ListTodo, 'detail-panel': PanelRight, logbook: Notebook, pin: Pin,
  // modo imersivo/zen: entrar (abrir a tela toda) e sair (voltar ao menu)
  zen: Maximize2, 'zen-exit': Minimize2,
  insight: Lightbulb, lunch: Coffee, sleep: BedDouble, evening: Sunset,
  // editor de Markdown (notas das tarefas): barra de formatação
  bold: Bold, italic: Italic, code: Code, quote: Quote, table: Table, heading: Heading2, 'list-ordered': ListOrdered,
  // categorias de gasto (Nami)
  food: Apple, dining: Utensils, game: Gamepad2, car: Car, shirt: Shirt, school: GraduationCap, gift: Gift, pill: Pill, laptop: Laptop, pet: PawPrint,
  // treino (agente de exemplo da página /design)
  workout: Dumbbell, run: Route, hiit: Flame, mobility: Leaf, steps: Footprints, heart: Heart, pulse: HeartPulse, energy: Zap, star: Star,
  // diário (Violet, spec 076): tipos de bullet, fonte, cartas, valores e o dado do Memory lane
  idea: Lightbulb, wisdom: Gem, dream: CloudMoon, font: Type, 'text-lines': AlignLeft, seal: Stamp, values: Compass, dice: Dices,
  // pessoas (Komi, spec 077): aniversário, chamada de vídeo e mesclar duas pessoas; `gift`, `phone`, `people`, `heart` e `work` já existem acima
  cake: Cake, video: Video, merge: GitMerge,
  // nutrição (Maomao, spec 084): foto do prato, água/hidratação e peso
  camera: Camera, image: ImageIcon, share: Share2, barcode: ScanBarcode, scan: ScanText, water: Droplets, weight: Scale,
  // explorador do Caderno (Kurisu, spec 090): marca, nova nota, modos da lateral e abrir/ocultar a lateral
  notebook: NotebookPen, 'note-add': FilePlus2, files: Files, tags: Tags, 'collapse-all': ChevronsDownUp,
  'side-open': PanelLeft, 'side-close': PanelLeftClose, 'detail-close': PanelRightClose, backlink: CornerDownRight, outlink: ArrowUpRight,
} as const satisfies Record<string, LucideIcon>

export type IconName = keyof typeof ICONS
