export const roadKinds = {
  restricted:'Обмежений рух', rough:'Погана дорога',
  roadside:'Точка біля дороги', luggage:'Дозволена посадка з багажем',
};

export function distance(a,b) {
  const rad = degrees => degrees * Math.PI / 180;
  const h = Math.sin(rad(b[0]-a[0])/2)**2 +
    Math.cos(rad(a[0]))*Math.cos(rad(b[0]))*Math.sin(rad(b[1]-a[1])/2)**2;
  return 12742000*Math.asin(Math.sqrt(Math.min(1,h)));
}

export function readRoads(roads) {
  if (!Array.isArray(roads) || roads.length > 200) throw new Error('Некоректний список дорожніх позначок.');
  return roads.map(({name,kind,point,radius}) => {
    if (typeof name !== 'string' || !name.trim() || name.length > 100 || !Object.hasOwn(roadKinds,kind) ||
        !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite) ||
        Math.abs(point[0])>90 || Math.abs(point[1])>180 || !Number.isInteger(radius) || radius<5 || radius>1000) {
      throw new Error('Перевірте назву, координати, категорію та радіус позначки (5–1000 м).');
    }
    return {name:name.trim(),kind,point,radius};
  });
}

export function checkPickup(trip, roads) {
  const point=trip.markers.pickup;
  const luggage=trip.options.wishes.includes('luggage');
  const blocked=point && roads.find(road=>['restricted','rough'].includes(road.kind) && distance(point,road.point)<=road.radius);
  const allowedLuggage=point && roads.some(road=>road.kind==='luggage' && distance(point,road.point)<=road.radius);
  const reason=!point && roads.length ? 'Позначте точку посадки для перевірки під’їзду' : blocked ? roadKinds[blocked.kind] : luggage && !allowedLuggage ?
    'Для посадки з багажем виберіть дозволене місце' : '';
  const alternatives=roads.filter(road=>(luggage ? road.kind==='luggage' : ['roadside','luggage'].includes(road.kind)) &&
    !roads.some(zone=>['restricted','rough'].includes(zone.kind) && distance(road.point,zone.point)<=zone.radius));
  if (point) alternatives.sort((a,b)=>distance(point,a.point)-distance(point,b.point));
  return {reason, alternatives:alternatives.slice(0,3)};
}

export function nearbyPickup(point, origin, maxMeters) {
  return Boolean(point && origin && distance(point,origin)<=maxMeters);
}
