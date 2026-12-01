// LAST BELL — global constants and level layout.
export const CELL = 2.4;          // size of one map cell (metres)
export const SUB = 4;             // nav/collision subdivisions per cell
export const SS = CELL / SUB;     // size of one sub-cell (0.6 m)
export const WALL_H = 3.0;
export const EYE = 1.62;
export const EYE_CROUCH = 1.0;

// '#' wall, lowercase = room floor, '.' corridor
// Doors: D plain, R red key, B blue key, P needs power, S keycard, E main exit gate
export const MAP = [
  '#####################################',
  '#ccccccc#ccccccc#lllllllll#kkkkkkkkk#',
  '#ccccccc#ccccccc#lllllllll#kkkkkkkkk#',
  '#ccccccc#ccccccc#lllllllll#kkkkkkkkk#',
  '#ccccccc#ccccccc#lllllllll#kkkkkkkkk#',
  '####D#######D########D#########D#####',
  '#...................................#',
  '#...................................#',
  '####R############...############D####',
  '#ttttttt#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#ttttttt#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#ttttttt#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#ttttttt#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#ttttttt#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#########hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#mmmmmmm#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#mmmmmmm#hhhhhhhhhhhhhhhhhhh#ggggggg#',
  '#mmmmmmm#########...#################',
  '#mmmmmmmP...........................#',
  '#mmmmmmm#...........................#',
  '#mmmmmmm###P#####...####S#######B####',
  '#mmmmmmm#dddddd#vvvvv#ssssss#bbbbbbb#',
  '#mmmmmmm#dddddd#vvvvv#ssssss#bbbbbbb#',
  '#mmmmmmm#dddddd#vvvvv#ssssss#bbbbbbb#',
  '#mmmmmmm#dddddd#vvvvv#ssssss#bbbbbbb#',
  '#mmmmmmm#dddddd#vvvvv#ssssss#bbbbbbb#',
  '##################E##################',
];
export const W = MAP[0].length;
export const H = MAP.length;
for (const r of MAP) if (r.length !== W) throw new Error('MAP row length mismatch: ' + r);

export const REGION_NAME = {
  '.': 'Коридор', c: 'Класс', l: 'Библиотека', k: 'Столовая', t: 'Щитовая', h: 'Главный холл',
  g: 'Спортзал', m: 'Медкабинет', d: 'Кабинет директора', v: 'Вестибюль', s: 'Пост охраны', b: 'Подвал',
};
export const FLOOR_TEX = {
  '.': 'linoleum', c: 'parquet', l: 'darkwood', k: 'tile', t: 'concrete', h: 'marble',
  g: 'gymwood', m: 'whitetile', d: 'carpet', v: 'marble', s: 'linoleum', b: 'concrete',
};
export const DOOR_CHARS = 'DRPSBE';
export const DOOR_LOCK = { D: null, R: 'key_red', B: 'key_blue', P: 'power', S: 'keycard', E: 'gate' };

export const ITEM_DEFS = {
  flashlight: { name: 'Фонарик', desc: 'Старый металлический фонарь. Включается кнопкой «ФОНАРЬ». Батарея садится.' },
  battery:    { name: 'Батарейка', desc: 'Выберите в инвентаре и нажмите «ИСП.», чтобы зарядить фонарик.' },
  fuse:       { name: 'Предохранитель', desc: 'Керамический предохранитель. Электрощит в щитовой ждёт три таких.' },
  key_red:    { name: 'Красный ключ', desc: 'Бирка: «ЩИТОВАЯ».' },
  key_blue:   { name: 'Синий ключ', desc: 'Бирка: «ПОДВАЛ».' },
  keycard:    { name: 'Карта доступа', desc: 'Пропуск охраны. Открывает дверь поста охраны.' },
  crowbar:    { name: 'Лом', desc: 'Тяжёлый и ржавый. Им можно что-нибудь поддеть.' },
};
export const INV_SIZE = 6;

export const DIFFICULTY = {
  easy:      { lives: 5, speed: 0.85, view: 0.8, label: 'ЛЁГКАЯ' },
  normal:    { lives: 3, speed: 1.0, view: 1.0, label: 'НОРМАЛЬНАЯ' },
  nightmare: { lives: 1, speed: 1.15, view: 1.25, label: 'КОШМАР' },
};

// pr = multiplier of devicePixelRatio, cap = max resulting pixel ratio
export const GFX = {
  low:    { pr: 0.5, cap: 1.0, shadows: false, lights: 2, tex: 256, fog: 0.07, lambert: true },
  medium: { pr: 0.75, cap: 1.25, shadows: false, lights: 4, tex: 512, fog: 0.058, lambert: false },
  high:   { pr: 1.0, cap: 2.0, shadows: true, lights: 6, tex: 512, fog: 0.05, lambert: false },
};

// Item spawn candidates in cell coordinates. One spot is picked per entry (seeded).
export const ITEM_PLAN = [
  { type: 'flashlight', spots: [[2, 1], [6, 1]] },
  { type: 'key_red', spots: [[18, 1], [25, 4], [22, 2]] },
  { type: 'fuse', spots: [[2, 12]] },
  { type: 'fuse', spots: [[28, 1], [35, 4]] },
  { type: 'fuse', spots: [[30, 15], [35, 10]] },
  { type: 'crowbar', spots: [[33, 2], [34, 15]] },
  { type: 'key_blue', spots: [[2, 24], [6, 22]] },
  { type: 'battery', spots: [[13, 2], [9, 3]] },
  { type: 'battery', spots: [[10, 15], [26, 10]] },
  { type: 'battery', spots: [[30, 19], [11, 18]] },
  { type: 'battery', spots: [[23, 3], [4, 24]] },
];

export const NOTES = [
  { id: 'n1', cell: [5, 4], title: 'Тетрадный лист', text: 'Если ты это читаешь — двигайся тихо.\nОн слышит бег, хлопающие двери и брошенные вещи.\nЕсли увидит — беги и прячься в шкафчик, пока он тебя не заметил.\n\nКлюч от щитовой директор хранил в библиотеке.' },
  { id: 'n2', cell: [5, 9], title: 'Записка электрика', text: 'Щит обесточен. Нужны ТРИ предохранителя.\nОдин оставил здесь. Остальные растащили —\nпосмотри в столовой и в спортзале.\nБез питания не работают ни медкабинет, ни кабинет директора, ни пост охраны.' },
  { id: 'n3', cell: [10, 22], title: 'Ежедневник директора', text: 'Код от сейфа сменил. Теперь это год основания школы —\nне забуду, табличка висит прямо в холле.\nВ сейфе — карта доступа охраны.' },
  { id: 'n4', cell: [23, 22], title: 'Инструкция поста', text: 'Пульт открывает электромагнитный замок главных ворот.\nВНИМАНИЕ: при открытии срабатывает сирена.\nПосле сигнала у вас будет мало времени.' },
  { id: 'n5', cell: [6, 16], title: 'Медицинская карта (обрывок)', text: '...сторож опять спускался в подвал. Говорит, что из старого ливнёвого коллектора можно выбраться к реке.\nРешётку голыми руками не открыть — нужно что-то тяжёлое, чтобы поддеть.\nКлюч от подвала я храню здесь.' },
  { id: 'n6', cell: [20, 7], title: 'Вырезка из газеты', text: '«...после пожара 1989 года школу закрыли. Сторож, работавший здесь тридцать лет, отказался уходить. Местные называют его Смотрителем. Говорят, он до сих пор делает обход каждую ночь».' },
];

// Lockers players can hide in: [cellX, cellY, wall side]
export const LOCKERS = [
  [7, 6, 'n'], [16, 6, 'n'], [27, 7, 's'], [1, 6, 'w'], [14, 19, 's'], [26, 18, 'n'],
  [35, 19, 'e'], [10, 16, 's'], [25, 1, 'n'], [5, 25, 's'], [34, 13, 'e'], [30, 1, 'n'],
];

export const PATROL = [
  [4, 6], [18, 7], [33, 6], [12, 18], [25, 19], [34, 18], [18, 12], [21, 2], [31, 3], [32, 12],
  [12, 3], [11, 11], [26, 14], [4, 3], [18, 23],
];
export const ENEMY_SPAWN = [18, 13];
export const PLAYER_SPAWNS = [[3, 3], [5, 2], [11, 3], [13, 3]];
export const FIXED = {
  fusebox: [7, 10, 'e'], safe: [14, 25], panel: [27, 23, 'e'], grate: [34, 24], plaque: [15, 9, 'n'],
};
